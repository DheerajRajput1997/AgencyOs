# C:\Users\dharminder.singh\Documents\AgencyOS\billing\views.py

import os
import datetime
import calendar
import openpyxl
import json
import threading
from io import BytesIO
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.db.models import Sum, Count, Q
from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.paginator import Paginator
from django.utils.timezone import now
from django.core.mail import EmailMultiAlternatives
from django.core.files.base import ContentFile
from django.core.exceptions import PermissionDenied

from clients.models import Project, ProjectAllocation
from employees.models import Employee
from attendance.models import TimesheetEntry 
from inventory.models import AssetType, AssetAssignment, Asset
from .models import ProjectBillingConfig, BillingRule, BillingWorksheet, BillingLineItem, BillingArtifact, EmailTemplate
from .utils import get_billing_metrics, evaluate_formula

# ==============================================================
# SECURITY HELPERS (Row Level Security & IDOR Prevention)
# ==============================================================

def get_billing_access_level(user):
    """Fetches the exact Matrix Permission level for the Billing Module."""
    if user.is_superuser:
        return 'full'
    try:
        from management.models import UserModulePermission
        perm = UserModulePermission.objects.get(user=user, module_name='billing')
        return perm.access_level
    except Exception:
        return 'none'

def get_accessible_projects(user):
    """Row Level Security: Filters projects based on matrix matrix rules."""
    access_level = get_billing_access_level(user)
    if access_level in ['edit', 'full']:
        return Project.objects.all()
    elif access_level == 'view' and hasattr(user, 'employee'):
        return Project.objects.filter(internal_poc=user.employee)
    return Project.objects.none()

def safe_decimal(value, default='0.00'):
    """🛡️ SECURITY FIX: Strict Decimal Casting to prevent Float distortion & 500 errors."""
    if value is None: return Decimal(default)
    try:
        cleaned = str(value).strip().replace(',', '').replace('₹', '').replace('$', '')
        if not cleaned: return Decimal(default)
        return Decimal(cleaned)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)

# ==============================================================
# BACKGROUND EMAIL WORKER
# ==============================================================
def send_email_in_background(subject, body_text, body_html, to_emails, cc_emails, attachments, worksheet_id, success_audit_msg):
    """Runs asynchronously to prevent UI freezing. Logs success/failure to the Audit Trail."""
    try:
        msg = EmailMultiAlternatives(
            subject=subject, 
            body=body_text, 
            from_email=None,
            to=to_emails, 
            cc=cc_emails
        )
        msg.attach_alternative(body_html, "text/html")
        
        for file_path in attachments:
            if os.path.exists(file_path):
                msg.attach_file(file_path)
                
        msg.send(fail_silently=False)
        
        ws = BillingWorksheet.objects.get(id=worksheet_id)
        ws.system_audits = (ws.system_audits or "") + success_audit_msg
        ws.save(update_fields=['system_audits'])
    except Exception as e:
        ws = BillingWorksheet.objects.get(id=worksheet_id)
        error_msg = f"\n[{now().strftime('%Y-%m-%d %H:%M')}] ❌ ERROR: Email failed to send! Reason: {str(e)}"
        ws.system_audits = (ws.system_audits or "") + error_msg
        ws.save(update_fields=['system_audits'])

def generate_billing_table_html(worksheet, currency):
    """Generates the HTML summary table for the email body."""
    lines = worksheet.line_items.all()
    if not lines:
        return ""
        
    html = """
    <br><br>
    <table style="width: 100%; border-collapse: collapse; text-align: left; font-size: 13px; font-family: Arial, sans-serif; border: 1px solid #dee2e6;">
        <thead style="background-color: #f8f9fa;">
            <tr>
                <th style="border: 1px solid #dee2e6; padding: 8px;">Resource / Desc</th>
                <th style="border: 1px solid #dee2e6; padding: 8px;">Period</th>
                <th style="border: 1px solid #dee2e6; padding: 8px; text-align: center;">Qty/Hrs</th>
                <th style="border: 1px solid #dee2e6; padding: 8px; text-align: right;">Rate</th>
                <th style="border: 1px solid #dee2e6; padding: 8px; text-align: right;">Total</th>
            </tr>
        </thead>
        <tbody>
    """
    for line in lines:
        desc = f"{line.employee.first_name} {line.employee.last_name}" if line.employee else line.description
        period = f"{line.start_date.strftime('%d/%m/%y')} - {line.end_date.strftime('%d/%m/%y')}"
        html += f"""
            <tr>
                <td style="border: 1px solid #dee2e6; padding: 8px;">{desc}</td>
                <td style="border: 1px solid #dee2e6; padding: 8px;">{period}</td>
                <td style="border: 1px solid #dee2e6; padding: 8px; text-align: center;">{line.quantity}</td>
                <td style="border: 1px solid #dee2e6; padding: 8px; text-align: right;">{currency} {line.rate_used}</td>
                <td style="border: 1px solid #dee2e6; padding: 8px; text-align: right;">{currency} {line.line_total}</td>
            </tr>
        """
    html += f"""
        </tbody>
    </table>
    <div style="text-align: right; margin-top: 15px; font-family: Arial, sans-serif; font-size: 14px;">
        <strong>Grand Total: <span style="color: #198754;">{currency} {worksheet.final_revenue}</span></strong>
    </div>
    """
    return html

# ==============================================================
# MONTHLY BILLING RUN ENGINE
# ==============================================================
@login_required
def billing_run_list(request):
    access_level = get_billing_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view the Billing Engine.")

    req_month = request.GET.get('month')
    if req_month:
        request.session['billing_run_month'] = req_month
        selected_month_str = req_month
    else:
        selected_month_str = request.session.get('billing_run_month', now().strftime('%Y-%m'))
        
    billing_data = []

    try:
        year, month = map(int, selected_month_str.split('-'))
        target_date = datetime.date(year, month, 1)
        _, last_day = calendar.monthrange(year, month)
        month_end = datetime.date(year, month, last_day)
        
        active_projects = get_accessible_projects(request.user).exclude(status='Archived').filter(
            start_date__lte=month_end
        ).filter(
            ~Q(status='CLOSED') | 
            Q(status='CLOSED', end_date__gte=target_date) |
            Q(status='CLOSED', end_date__isnull=True)
        ).select_related('client', 'billing_config')
        
        for project in active_projects:
            active_res_count = project.allocations.filter(
                active=True, start_date__lte=month_end
            ).filter(
                Q(end_date__isnull=True) | Q(end_date__gte=target_date)
            ).values('employee').distinct().count() 
            
            config = getattr(project, 'billing_config', None)
            po_number = config.po_number if config else project.po_number
            po_start = config.po_start_date if config else project.start_date
            po_end = config.po_expiry_date if config else project.end_date
            currency = config.currency if config else (project.currency or 'USD')

            worksheet = BillingWorksheet.objects.filter(project=project, billing_month=target_date).first()
            
            billing_data.append({
                'project': project,
                'po_number': po_number or "No PO Assigned",
                'po_start': po_start,
                'po_end': po_end,
                'currency': currency,
                'res_count': active_res_count,
                'worksheet': worksheet, 
            })
    except Exception:
        pass 

    context = {
        'selected_month': selected_month_str,
        'billing_data': billing_data,
        'current_month_val': selected_month_str,
        'can_edit': access_level in ['edit', 'full']
    }
    return render(request, 'billing/billing_run_list.html', context)


@login_required
def start_monthly_billing(request, project_id, month_str):
    access_level = get_billing_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to start a billing run.")

    project = get_object_or_404(get_accessible_projects(request.user), id=project_id)
    year, month = map(int, month_str.split('-'))
    billing_date = datetime.date(year, month, 1)
    
    with transaction.atomic():
        config = getattr(project, 'billing_config', None)
        rate = config.default_exchange_rate if config else Decimal('1.0000')
        
        worksheet, created = BillingWorksheet.objects.get_or_create(
            project=project, 
            billing_month=billing_date,
            defaults={'prepared_by': request.user, 'status': 'DRAFT', 'exchange_rate': rate}
        )
        
        if created and config:
            fixed_rules = config.rules.filter(rule_type__in=['FIXED_FLAT', 'FIXED_PRORATED'])
            _, last_day = calendar.monthrange(billing_date.year, billing_date.month)
            month_end = billing_date.replace(day=last_day)
            
            items_to_create = [
                BillingLineItem(
                    worksheet=worksheet, rule_applied=rule, description=f"Auto-generated: {rule.name}",
                    quantity=Decimal('1.00'), rate_used=rule.rate, start_date=billing_date, end_date=month_end
                ) for rule in fixed_rules if not rule.requires_employee
            ]
            BillingLineItem.objects.bulk_create(items_to_create)
            
    messages.success(request, f"Billing Phase started for {project.project_name}!")
    return redirect(f"/billing/run/?month={month_str}")


@login_required
def delete_monthly_billing(request, worksheet_id):
    access_level = get_billing_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to delete worksheets.")

    worksheet = get_object_or_404(BillingWorksheet.objects.filter(project__in=get_accessible_projects(request.user)), id=worksheet_id)
    month_str = worksheet.billing_month.strftime('%Y-%m')
    
    if request.method == 'POST':
        if worksheet.status == 'DRAFT':
            worksheet.delete()
            messages.success(request, "Draft Worksheet successfully deleted and reset.")
        else:
            messages.error(request, "You cannot delete finalized or locked worksheets.")
            
    return redirect(f"/billing/run/?month={month_str}")

# ==============================================================
# EXISTING DASHBOARD & CONFIG VIEWS
# ==============================================================

@login_required
def billing_dashboard(request):
    access_level = get_billing_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view the Billing Module.")

    accessible_projects = get_accessible_projects(request.user)
    today = datetime.date.today()
    start_date_str = request.GET.get('start_date', f"{today.year}-01-01")
    end_date_str = request.GET.get('end_date', f"{today.year}-12-31")
    
    try:
        start_date = datetime.datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.datetime.strptime(end_date_str, '%Y-%m-%d').date()
    except ValueError:
        start_date = datetime.date(today.year, 1, 1)
        end_date = datetime.date(today.year, 12, 31)

    worksheets = BillingWorksheet.objects.filter(
        project__in=accessible_projects,
        billing_month__gte=start_date,
        billing_month__lte=end_date
    )

    est_revenue = worksheets.exclude(status='APPROVED').aggregate(r=Sum('base_usd_total'))['r'] or Decimal('0.00')
    total_revenue = worksheets.aggregate(r=Sum('base_usd_total'))['r'] or Decimal('0.00')
    current_resources = Employee.objects.filter(status='ACTIVE').count()
    total_projects = accessible_projects.exclude(status='Archived').count()

    mom_data = worksheets.values('billing_month').annotate(
        revenue=Sum('base_usd_total'),
        billed_headcount=Count('line_items__employee', distinct=True)
    ).order_by('billing_month')
    
    labels_mom, values_rev, values_billed_hc, values_tot_hc = [], [], [], []
    for item in mom_data:
        m_start = item['billing_month']
        _, l_day = calendar.monthrange(m_start.year, m_start.month)
        m_end = m_start.replace(day=l_day)
        
        labels_mom.append(m_start.strftime('%b %Y'))
        values_rev.append(float(item['revenue'] or 0))
        values_billed_hc.append(item['billed_headcount'])
        
        tot_active = Employee.objects.filter(
            joining_date__lte=m_end
        ).filter(
            Q(exit_date__isnull=True) | Q(exit_date__gte=m_start)
        ).count()
        values_tot_hc.append(tot_active)

    proj_data = list(worksheets.values('project__project_name').annotate(
        revenue=Sum('base_usd_total')
    ).filter(revenue__gt=0).order_by('-revenue'))
    
    top_5 = proj_data[:5]
    bottom_5 = proj_data[-5:] if len(proj_data) >= 5 else proj_data
    
    labels_top = [p['project__project_name'] for p in top_5]
    values_top = [float(p['revenue']) for p in top_5]
    labels_bot = [p['project__project_name'] for p in bottom_5]
    values_bot = [float(p['revenue']) for p in bottom_5]

    context = {
        'start_date': start_date_str, 'end_date': end_date_str,
        'est_revenue': float(est_revenue), 'total_revenue': float(total_revenue),
        'current_resources': current_resources, 'total_projects': total_projects,
        'labels_mom': json.dumps(labels_mom), 'values_revenue': json.dumps(values_rev),
        'values_billed_hc': json.dumps(values_billed_hc), 'values_total_hc': json.dumps(values_tot_hc),
        'labels_top': json.dumps(labels_top), 'values_top': json.dumps(values_top),
        'labels_bot': json.dumps(labels_bot), 'values_bot': json.dumps(values_bot),
    }
    return render(request, 'billing/dashboard.html', context)


@login_required
def worksheet_list(request):
    access_level = get_billing_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view Worksheets.")

    worksheets_qs = BillingWorksheet.objects.filter(project__in=get_accessible_projects(request.user)).select_related('project', 'project__client').annotate(
        billed_resource_count=Count('line_items__employee', distinct=True)
    ).order_by('-billing_month', 'project__project_name')

    status_filter = request.GET.get('status', '')
    if status_filter: worksheets_qs = worksheets_qs.filter(status=status_filter)

    project_filter = request.GET.get('project', '')
    if project_filter: worksheets_qs = worksheets_qs.filter(project__project_name__icontains=project_filter)

    paginator = Paginator(worksheets_qs, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    for sheet in page_obj:
        month_start = sheet.billing_month
        _, last_day = calendar.monthrange(month_start.year, month_start.month)
        month_end = month_start.replace(day=last_day)
        
        total_allocated = ProjectAllocation.objects.filter(
            project=sheet.project, start_date__lte=month_end
        ).filter(Q(end_date__isnull=True) | Q(end_date__gte=month_start)).count()
        sheet.total_allocated_resources = total_allocated

    return render(request, 'billing/worksheet_list.html', {
        'page_obj': page_obj, 'current_status': status_filter, 'current_project': project_filter
    })


@login_required
def configurator_list(request):
    access_level = get_billing_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view Configurations.")

    projects = get_accessible_projects(request.user).exclude(status='Archived').select_related(
        'client', 'billing_config'
    ).prefetch_related('billing_config__rules').order_by('project_name')
    return render(request, 'billing/configurator_list.html', {'projects': projects})


@login_required
def project_billing_config(request, project_id):
    access_level = get_billing_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view Billing Configs.")

    project = get_object_or_404(get_accessible_projects(request.user).select_related('client'), id=project_id)
    config, _ = ProjectBillingConfig.objects.get_or_create(
        project=project, defaults={'currency': 'USD', 'invoice_cycle': 'MONTHLY', 'default_exchange_rate': 1.0000}
    )

    if request.method == 'POST':
        if access_level not in ['edit', 'full']:
            raise PermissionDenied("You require Edit/Full permissions to modify configurations.")

        with transaction.atomic():
            if 'save_po_config' in request.POST:
                config.currency = request.POST.get('currency', 'USD')
                # 🛡️ SECURITY FIX: Safe Casting
                config.default_exchange_rate = safe_decimal(request.POST.get('default_exchange_rate'), default='1.0000')
                if config.currency == 'USD': config.default_exchange_rate = Decimal('1.0000')
                config.invoice_cycle = request.POST.get('invoice_cycle', 'MONTHLY')
                config.po_number = request.POST.get('po_number')
                
                # 🛡️ SECURITY FIX: Safe Casting
                config.po_value = safe_decimal(request.POST.get('po_value'), default='0.00')
                config.po_start_date = request.POST.get('po_start_date') or None
                config.po_expiry_date = request.POST.get('po_expiry_date') or None
                
                config.workflow_client_approval = request.POST.get('workflow_client_approval') == 'on'
                config.workflow_finance_push = request.POST.get('workflow_finance_push') == 'on'
                
                config.save()
                messages.success(request, "Master configuration & Workflow logic saved!")

            elif 'add_rule' in request.POST:
                BillingRule.objects.create(
                    config=config, 
                    name=request.POST.get('rule_name'), 
                    rule_type=request.POST.get('rule_type') or 'CUSTOM_MANUAL',
                    asset_category_id=request.POST.get('asset_category') or None, 
                    custom_formula=request.POST.get('custom_formula', 'qty * rate'),
                    requires_employee=request.POST.get('requires_employee') == 'on',
                    rate=safe_decimal(request.POST.get('rate'), default='0.00'), # 🛡️ SECURITY FIX
                    item_code=request.POST.get('item_code'),
                    apply_tax=request.POST.get('apply_tax') == 'on', 
                    tax_percentage=safe_decimal(request.POST.get('tax_percentage'), default='0.00') # 🛡️ SECURITY FIX
                )
                messages.success(request, "Billing Rule added successfully!")
                
            elif 'edit_rule' in request.POST:
                rule_id = request.POST.get('rule_id')
                rule = get_object_or_404(BillingRule, id=rule_id, config=config)
                rule.name = request.POST.get('rule_name')
                rule.rule_type = request.POST.get('rule_type') or 'CUSTOM_MANUAL'
                rule.asset_category_id = request.POST.get('asset_category') or None
                rule.custom_formula = request.POST.get('custom_formula', 'qty * rate')
                rule.requires_employee = request.POST.get('requires_employee') == 'on'
                rule.rate = safe_decimal(request.POST.get('rate'), default='0.00') # 🛡️ SECURITY FIX
                rule.item_code = request.POST.get('item_code')
                rule.apply_tax = request.POST.get('apply_tax') == 'on'
                rule.tax_percentage = safe_decimal(request.POST.get('tax_percentage'), default='0.00') # 🛡️ SECURITY FIX
                rule.save()
                messages.success(request, "Billing Rule updated successfully!")

            elif 'delete_rule' in request.POST:
                rule_id = request.POST.get('rule_id')
                BillingRule.objects.filter(id=rule_id, config=config).delete()
                messages.warning(request, "Billing rule removed.")

        return redirect('project_billing_config', project_id=project.id)

    rules = config.rules.all()
    allocations = project.allocations.filter(active=True).select_related('employee')
    
    dynamic_templates = list(BillingRule.objects.exclude(custom_formula='').values('name', 'custom_formula', 'rule_type', 'requires_employee').distinct())

    return render(request, 'billing/configurator.html', {
        'project': project, 'config': config, 'rules': rules, 'allocations': allocations,
        'rule_types': BillingRule.RuleTypeChoices.choices,
        'asset_types': AssetType.objects.all(), 
        'currency_choices': ProjectBillingConfig._meta.get_field('currency').choices,
        'dynamic_templates': dynamic_templates,
        'can_edit': access_level in ['edit', 'full']
    })

@login_required
def create_worksheet(request, project_id):
    access_level = get_billing_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to create worksheets.")

    project = get_object_or_404(get_accessible_projects(request.user), id=project_id)
    if request.method == 'POST':
        month_str = request.POST.get('billing_month')
        if month_str:
            year, month = month_str.split('-')
            billing_date = datetime.date(int(year), int(month), 1)

            with transaction.atomic():
                config = getattr(project, 'billing_config', None)
                rate = config.default_exchange_rate if config else Decimal('1.0000')
                worksheet, created = BillingWorksheet.objects.get_or_create(
                    project=project, billing_month=billing_date,
                    defaults={'prepared_by': request.user, 'status': 'DRAFT', 'exchange_rate': rate}
                )

                if created and config:
                    fixed_rules = config.rules.filter(rule_type__in=['FIXED_FLAT', 'FIXED_PRORATED'])
                    _, last_day = calendar.monthrange(billing_date.year, billing_date.month)
                    month_end = billing_date.replace(day=last_day)
                    
                    items_to_create = [
                        BillingLineItem(
                            worksheet=worksheet, rule_applied=rule, description=f"Auto-generated: {rule.name}",
                            quantity=Decimal('1.00'), rate_used=rule.rate, start_date=billing_date, end_date=month_end
                        ) for rule in fixed_rules if not rule.requires_employee
                    ]
                    BillingLineItem.objects.bulk_create(items_to_create)

            messages.success(request, f"Worksheet for {billing_date.strftime('%b %Y')} ready.")
            return redirect('worksheet_detail', worksheet_id=worksheet.id)
    return redirect('configurator_list')

@login_required
def export_worksheet_excel(request, worksheet_id):
    access_level = get_billing_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to export data.")

    worksheet = get_object_or_404(BillingWorksheet.objects.filter(project__in=get_accessible_projects(request.user)), id=worksheet_id)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Billing - {worksheet.billing_month.strftime('%b %Y')}"
    
    headers = ["Line ID", "Resource / Description", "Rule Applied", "Period Start", "Period End", "Quantity", "Rate", "Calculated Total"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = openpyxl.styles.Font(bold=True)
        cell.fill = openpyxl.styles.PatternFill(start_color="D3D3D3", fill_type="solid")

    lines = worksheet.line_items.select_related('employee', 'rule_applied').all()
    for line in lines:
        resource = f"{line.employee.first_name} {line.employee.last_name}" if line.employee else line.description
        rule_name = line.rule_applied.name if line.rule_applied else "Manual"
        ws.append([
            line.id, resource, rule_name, 
            line.start_date.strftime('%Y-%m-%d') if line.start_date else "",
            line.end_date.strftime('%Y-%m-%d') if line.end_date else "",
            float(line.quantity), float(line.rate_used), float(line.line_total) # Safe to float here for Excel representation
        ])
    
    for col in ws.columns:
        max_length = 0
        for cell in col:
            try:
                if len(str(cell.value)) > max_length: max_length = len(cell.value)
            except: pass
        ws.column_dimensions[col[0].column_letter].width = (max_length + 2)

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename={worksheet.project.project_name.replace(" ", "_")}_Billing_{worksheet.billing_month.strftime("%b_%Y")}.xlsx'
    wb.save(response)
    return response


@login_required
def worksheet_detail(request, worksheet_id):
    access_level = get_billing_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view Worksheets.")

    can_edit = access_level in ['edit', 'full']

    worksheet = get_object_or_404(BillingWorksheet.objects.filter(project__in=get_accessible_projects(request.user)).select_related('project', 'project__billing_config', 'project__client'), id=worksheet_id)
    project = worksheet.project
    config = getattr(project, 'billing_config', None)
    rules = config.rules.all() if config else []
    
    allocations = project.allocations.filter(active=True).select_related('employee')
    asset_allocations = AssetAssignment.objects.filter(
        assigned_project=project, is_active=True, is_billable=True
    ).select_related('asset', 'asset__asset_type')
    
    billing_month = worksheet.billing_month
    _, last_day = calendar.monthrange(billing_month.year, billing_month.month)
    month_start_date = billing_month
    month_end_date = billing_month.replace(day=last_day)

    def render_tags(text):
        if not text: return ""
        return text.replace('{client_name}', project.client.company_name)\
                   .replace('{project_name}', project.project_name)\
                   .replace('{billing_month}', billing_month.strftime('%B %Y'))\
                   .replace('{sender_name}', request.user.first_name)

    if request.method == 'POST':
        if not can_edit:
            raise PermissionDenied("You require Edit/Full permissions to modify worksheet details.")

        with transaction.atomic():
            
            if 'generate_system_invoice' in request.POST:
                try:
                    from xhtml2pdf import pisa
                    
                    currency = config.currency if config else 'USD'
                    invoice_html = f"""
                    <html>
                    <head>
                    <style>
                        body {{ font-family: Helvetica, sans-serif; color: #072942; }}
                        h1 {{ color: #2DBFF9; font-size: 28px; margin-bottom: 5px; }}
                        .header-table {{ width: 100%; margin-bottom: 30px; }}
                        .header-table td {{ border: none; padding: 0; }}
                        .meta-info {{ background-color: #E8F0F2; padding: 10px; border-radius: 4px; }}
                        table.grid {{ width: 100%; border-collapse: collapse; margin-top: 20px; font-size: 12px; }}
                        table.grid th, table.grid td {{ padding: 10px; border: 1px solid #ddd; text-align: left; }}
                        table.grid th {{ background-color: #072942; color: #ffffff; }}
                        .text-right {{ text-align: right !important; }}
                        .total-row {{ font-weight: bold; background-color: #f8f9fa; }}
                        .grand-total {{ text-align: right; font-size: 20px; font-weight: bold; margin-top: 20px; color: #43E098; }}
                    </style>
                    </head>
                    <body>
                        <table class="header-table">
                            <tr>
                                <td>
                                    <h1>SYSTEM INVOICE</h1>
                                    <p><strong>To:</strong> {project.client.company_name}<br>
                                    <strong>Project:</strong> {project.project_name}</p>
                                </td>
                                <td class="text-right">
                                    <div class="meta-info">
                                        <strong>Date:</strong> {now().strftime('%d %B %Y')}<br>
                                        <strong>Billing Period:</strong> {billing_month.strftime('%B %Y')}<br>
                                        <strong>PO Number:</strong> {config.po_number if config and config.po_number else 'N/A'}<br>
                                        <strong>Currency:</strong> {currency}
                                    </div>
                                </td>
                            </tr>
                        </table>
                        
                        <table class="grid">
                            <thead>
                                <tr>
                                    <th>Description</th>
                                    <th>Service Period</th>
                                    <th class="text-right">Qty/Hours</th>
                                    <th class="text-right">Rate</th>
                                    <th class="text-right">Total</th>
                                </tr>
                            </thead>
                            <tbody>
                    """
                    for line in worksheet.line_items.all():
                        if line.employee: desc = f"{line.employee.first_name} {line.employee.last_name}"
                        elif line.asset_source: desc = f"[{line.asset_source.asset_tag}] {line.asset_source.asset_type.name}"
                        else: desc = line.description
                        
                        invoice_html += f"""
                            <tr>
                                <td>{desc}</td>
                                <td>{line.start_date.strftime('%d-%b')} to {line.end_date.strftime('%d-%b')}</td>
                                <td class="text-right">{line.quantity}</td>
                                <td class="text-right">{currency} {line.rate_used}</td>
                                <td class="text-right">{currency} {line.line_total}</td>
                            </tr>
                        """
                        
                    invoice_html += f"""
                            </tbody>
                        </table>
                        <div class="grand-total">Total Due ({currency}): {worksheet.final_revenue}</div>
                        <p style="margin-top:40px; font-size: 10px; color: #777; text-align:center;">
                            Generated automatically via AgencyOS Billing Engine.
                        </p>
                    </body>
                    </html>
                    """
                    
                    result = BytesIO()
                    pdf = pisa.pisaDocument(BytesIO(invoice_html.encode("UTF-8")), result)
                    if not pdf.err:
                        file_name = f"Invoice_{project.project_name.replace(' ', '_')}_{billing_month.strftime('%b_%Y')}.pdf"
                        pdf_file = ContentFile(result.getvalue(), name=file_name)
                        
                        BillingArtifact.objects.create(
                            worksheet=worksheet, 
                            file=pdf_file, 
                            artifact_type='FINAL_INVOICE', 
                            uploaded_by=request.user
                        )
                        
                        worksheet.status = 'APPROVED'
                        worksheet.system_audits = (worksheet.system_audits or "") + f"\n[{now().strftime('%Y-%m-%d %H:%M')}] System PDF Invoice Auto-Generated."
                        worksheet.save()
                        messages.success(request, "Invoice PDF successfully generated and saved to the Vault!")
                    else:
                        messages.error(request, "Error compiling the PDF.")
                
                except ImportError:
                    messages.error(request, "FATAL ERROR: You must run 'pip install xhtml2pdf' to enable System PDF Generation.")

            elif any(key in request.POST for key in ['send_client_email', 'send_finance_email', 'send_final_invoice']):
                action_type = None
                if 'send_client_email' in request.POST: action_type = 'CLIENT_APPROVAL'
                elif 'send_finance_email' in request.POST: action_type = 'FINANCE_PUSH'
                elif 'send_final_invoice' in request.POST: action_type = 'CLIENT_INVOICE'

                email_to = request.POST.get('email_to')
                email_cc = request.POST.get('email_cc')
                
                raw_subject = request.POST.get('email_subject')
                raw_body = request.POST.get('email_body')
                subject = render_tags(raw_subject)
                body_text = render_tags(raw_body)
                body_html = body_text.replace('\n', '<br>')
                
                selected_artifacts = request.POST.getlist('selected_artifacts')
                
                if request.POST.get('save_as_default') == '1':
                    EmailTemplate.objects.update_or_create(
                        template_type=action_type, defaults={'subject': raw_subject, 'body_text': raw_body}
                    )
                
                if request.POST.get('include_table') == '1':
                    currency = config.currency if config else 'USD'
                    body_html += generate_billing_table_html(worksheet, currency)

                if action_type == 'CLIENT_INVOICE':
                    invoice_file = request.FILES.get('final_invoice_file')
                    if invoice_file:
                        new_art = BillingArtifact.objects.create(worksheet=worksheet, file=invoice_file, artifact_type='FINAL_INVOICE', uploaded_by=request.user)
                        selected_artifacts.append(new_art.id)
                
                attachments = []
                for art_id in selected_artifacts:
                    art = BillingArtifact.objects.get(id=art_id)
                    if os.path.exists(art.file.path):
                        attachments.append(art.file.path)
                        
                cc_list = [e.strip() for e in email_cc.split(',') if e.strip()] if email_cc else []
                
                if action_type == 'CLIENT_APPROVAL':
                    worksheet.status = 'PENDING_CLIENT'
                    worksheet.client_email_sent_at = now()
                    worksheet.client_email_sent_by = request.user
                    audit_msg = f"\n[{now().strftime('%Y-%m-%d %H:%M')}] ✅ {request.user.first_name} sent Approval Email to {email_to}."
                elif action_type == 'FINANCE_PUSH':
                    worksheet.status = 'PENDING_FINANCE'
                    worksheet.finance_email_sent_at = now()
                    worksheet.finance_email_sent_by = request.user
                    audit_msg = f"\n[{now().strftime('%Y-%m-%d %H:%M')}] ✅ {request.user.first_name} pushed data to Finance ({email_to})."
                else:
                    worksheet.status = 'INVOICED'
                    worksheet.invoice_sent_at = now()
                    worksheet.invoice_sent_by = request.user
                    audit_msg = f"\n[{now().strftime('%Y-%m-%d %H:%M')}] ✅ {request.user.first_name} sent Final Invoice to Client ({email_to})."
                
                worksheet.save()
                
                threading.Thread(
                    target=send_email_in_background,
                    args=(subject, body_text, body_html, [email_to], cc_list, attachments, worksheet.id, audit_msg)
                ).start()
                
                messages.success(request, "Email queued for background delivery! Check System Audits log in a moment to verify success.")

            elif 'bulk_add_resources' in request.POST:
                rule_id = request.POST.get('bulk_rule_id')
                rule = BillingRule.objects.filter(id=rule_id).first()
                if rule:
                    audit_append = f"\n[{now().strftime('%Y-%m-%d %H:%M')}] System Run: Auto-Hydrate for '{rule.name}'\n"
                    prev_month_start = (month_start_date.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)

                    if rule.requires_employee:
                        alloc_pool = ProjectAllocation.objects.filter(
                            project=project, active=True
                        ).filter(
                            Q(end_date__isnull=True) | Q(end_date__gte=prev_month_start)
                        )

                        for alloc in alloc_pool:
                            emp_start = max(month_start_date, alloc.start_date) if alloc.start_date else month_start_date
                            emp_end = month_end_date
                            
                            warning_flag = False
                            warning_msg = ""
                            
                            if alloc.employee.exit_date and alloc.employee.exit_date < month_start_date:
                                continue 
                            elif alloc.employee.exit_date and alloc.employee.exit_date <= emp_end: 
                                emp_end = alloc.employee.exit_date
                                warning_flag = True
                                warning_msg = f"Employee Exiting ({emp_end.strftime('%d-%b')})"
                                audit_append += f" • Exit marked for {alloc.employee.first_name}.\n"
                                
                            elif alloc.end_date and alloc.end_date < month_start_date:
                                warning_flag = True
                                warning_msg = "SOW Expired (Grace Period)"
                            elif alloc.end_date and alloc.end_date <= emp_end: 
                                emp_end = alloc.end_date
                                warning_flag = True
                                warning_msg = f"SOW Ends This Month ({emp_end.strftime('%d-%b')})"

                            metrics = get_billing_metrics(alloc.employee, emp_start, emp_end)
                            
                            if 'hour' in rule.custom_formula.lower():
                                qty = TimesheetEntry.objects.filter(
                                    employee=alloc.employee, project=project, date__range=(emp_start, emp_end)
                                ).aggregate(t=Sum('hours_worked'))['t'] or Decimal('0.00')
                            elif 'work_days' in rule.custom_formula.lower() or 'worked_days' in rule.custom_formula.lower():
                                qty = metrics['worked_days']
                            else:
                                qty = Decimal('1.00')
                            
                            rate = alloc.bill_rate if alloc.bill_rate > 0 else rule.rate
                            
                            line = BillingLineItem(
                                worksheet=worksheet, rule_applied=rule, employee=alloc.employee,
                                description=f"{alloc.employee.first_name} {alloc.employee.last_name} - {rule.name}",
                                quantity=qty, rate_used=rate, start_date=emp_start, end_date=emp_end,
                                calendar_days=metrics['cal_days'], cal_worked_days=metrics.get('cal_worked_days', metrics['cal_days']),
                                workable_days=metrics['work_days'], worked_days=metrics['worked_days'], leave_days=metrics['leaves'],
                                has_warning=warning_flag, warning_message=warning_msg
                            )
                            line.save()
                    
                    elif rule.asset_category:
                        asset_pool = AssetAssignment.objects.filter(
                            assigned_project=project,
                            is_active=True,
                            is_billable=True,
                            asset__asset_type=rule.asset_category
                        ).filter(
                            Q(returned_date__isnull=True) | Q(returned_date__gte=prev_month_start)
                        ).select_related('asset', 'asset__asset_type')

                        for alloc in asset_pool:
                            asset_start = max(month_start_date, alloc.assigned_date) if alloc.assigned_date else month_start_date
                            asset_end = month_end_date
                            
                            warning_flag = False
                            warning_msg = ""

                            if alloc.returned_date and alloc.returned_date < month_start_date:
                                continue
                            elif alloc.returned_date and alloc.returned_date <= asset_end:
                                asset_end = alloc.returned_date
                                warning_flag = True
                                warning_msg = f"Asset Returned ({asset_end.strftime('%d-%b')})"
                                audit_append += f" • Return marked for {alloc.asset.asset_tag}.\n"
                            
                            cal_days = Decimal(str((asset_end - asset_start).days + 1))
                            qty = Decimal('1.00')
                            
                            if 'day' in rule.custom_formula.lower():
                                qty = cal_days

                            rate = alloc.monthly_billing_rate if alloc.monthly_billing_rate > 0 else rule.rate

                            line = BillingLineItem(
                                worksheet=worksheet, rule_applied=rule, asset_source=alloc.asset,
                                description=f"[{alloc.asset.asset_tag}] {alloc.asset.asset_type.name} - {rule.name}",
                                quantity=qty, rate_used=rate, start_date=asset_start, end_date=asset_end,
                                calendar_days=cal_days, cal_worked_days=cal_days, workable_days=cal_days, worked_days=cal_days, leave_days=Decimal('0.00'),
                                has_warning=warning_flag, warning_message=warning_msg
                            )
                            line.save()

                    worksheet.system_audits = (worksheet.system_audits or "") + audit_append
                    worksheet.save(update_fields=['system_audits'])
                    messages.success(request, f"Successfully auto-populated resources for {rule.name}.")

            elif 'extend_allocation' in request.POST:
                line_id = request.POST.get('extend_allocation')
                line = BillingLineItem.objects.get(id=line_id)
                alloc = ProjectAllocation.objects.filter(project=project, employee=line.employee).first()
                if alloc:
                    alloc.end_date = month_end_date
                    alloc.save()
                    line.has_warning = False
                    line.warning_message = None
                    line.save()
                    audit_msg = f"\n[{now().strftime('%Y-%m-%d %H:%M')}] User {request.user.first_name} extended SOW for {line.employee.first_name} to {month_end_date.strftime('%d-%b-%Y')}."
                    worksheet.system_audits = (worksheet.system_audits or "") + audit_msg
                    worksheet.save(update_fields=['system_audits'])
                    messages.success(request, f"Extended SOW for {line.employee.first_name}.")

            elif 'inline_update' in request.POST:
                line_ids = request.POST.getlist('line_ids')
                for line_id in line_ids:
                    line = BillingLineItem.objects.filter(id=line_id, worksheet=worksheet).first()
                    if line:
                        # 🛡️ SECURITY FIX: Replaced raw Decimal casts with safe_decimal()
                        if f'qty_{line_id}' in request.POST: line.quantity = safe_decimal(request.POST.get(f'qty_{line_id}'), default=line.quantity)
                        if f'rate_{line_id}' in request.POST: line.rate_used = safe_decimal(request.POST.get(f'rate_{line_id}'), default=line.rate_used)
                        if f'cal_days_{line_id}' in request.POST: line.calendar_days = safe_decimal(request.POST.get(f'cal_days_{line_id}'), default=line.calendar_days)
                        if f'cal_worked_days_{line_id}' in request.POST: line.cal_worked_days = safe_decimal(request.POST.get(f'cal_worked_days_{line_id}'), default=line.cal_worked_days)
                        if f'work_days_{line_id}' in request.POST: line.workable_days = safe_decimal(request.POST.get(f'work_days_{line_id}'), default=line.workable_days)
                        if f'worked_days_{line_id}' in request.POST: line.worked_days = safe_decimal(request.POST.get(f'worked_days_{line_id}'), default=line.worked_days)
                        if f'leaves_{line_id}' in request.POST: line.leave_days = safe_decimal(request.POST.get(f'leaves_{line_id}'), default=line.leave_days)
                        
                        s_val = request.POST.get(f'start_{line_id}')
                        e_val = request.POST.get(f'end_{line_id}')
                        if s_val: line.start_date = datetime.datetime.strptime(s_val, '%Y-%m-%d').date()
                        if e_val: line.end_date = datetime.datetime.strptime(e_val, '%Y-%m-%d').date()
                        
                        line.save()
                messages.success(request, "Inline inputs successfully updated and recalculated.")

            elif 'bulk_action' in request.POST:
                selected_ids = request.POST.getlist('selected_lines')
                action_type = request.POST.get('bulk_action_type')
                if selected_ids:
                    lines = BillingLineItem.objects.filter(id__in=selected_ids, worksheet=worksheet)
                    if action_type == 'delete':
                        lines.delete()
                        messages.success(request, f"Successfully deleted rows.")
                    else:
                        for line in lines:
                            # 🛡️ SECURITY FIX: Safe Casting
                            if action_type == 'update_qty' and request.POST.get('bulk_qty'): line.quantity = safe_decimal(request.POST.get('bulk_qty'))
                            elif action_type == 'update_rate' and request.POST.get('bulk_rate'): line.rate_used = safe_decimal(request.POST.get('bulk_rate'))
                            elif action_type == 'update_dates':
                                s_val = request.POST.get('bulk_start_date')
                                e_val = request.POST.get('bulk_end_date')
                                if s_val: line.start_date = datetime.datetime.strptime(s_val, '%Y-%m-%d').date()
                                if e_val: line.end_date = datetime.datetime.strptime(e_val, '%Y-%m-%d').date()
                            line.save() 
                        messages.success(request, f"Successfully updated rows.")

            elif 'import_excel' in request.POST:
                excel_file = request.FILES.get('excel_file')
                if excel_file and excel_file.name.endswith(('.xlsx', '.xls')):
                    try:
                        wb = openpyxl.load_workbook(excel_file)
                        ws = wb.active
                        count = 0
                        for row in ws.iter_rows(min_row=2, values_only=True):
                            if row[0]: 
                                line = BillingLineItem.objects.filter(id=row[0], worksheet=worksheet).first()
                                if line:
                                    # 🛡️ SECURITY FIX: Safe Casting
                                    line.quantity = safe_decimal(row[5]) if row[5] is not None else line.quantity
                                    line.rate_used = safe_decimal(row[6]) if row[6] is not None else line.rate_used
                                    line.save()
                                    count += 1
                        messages.success(request, f"Excel imported successfully. {count} lines updated.")
                    except Exception as e:
                        messages.error(request, f"Error parsing Excel. Details: {e}")

            elif 'add_line' in request.POST:
                rule_id = request.POST.get('rule_id')
                rule = BillingRule.objects.filter(id=rule_id).first() if rule_id else None
                
                # 🛡️ SECURITY FIX: Safe Casting
                rate = safe_decimal(request.POST.get('rate') or getattr(rule, 'rate', '0.00'))
                qty = safe_decimal(request.POST.get('quantity', '1.00'))
                
                raw_start = request.POST.get('start_date')
                raw_end = request.POST.get('end_date')
                try:
                    start_date = datetime.datetime.strptime(raw_start, '%Y-%m-%d').date() if raw_start else billing_month
                    end_date = datetime.datetime.strptime(raw_end, '%Y-%m-%d').date() if raw_end else month_end_date
                except ValueError:
                    start_date, end_date = billing_month, month_end_date

                employee_id = request.POST.get('employee_id')
                employee = Employee.objects.filter(id=employee_id).first() if employee_id else None
                
                asset_id = request.POST.get('asset_id')
                asset_source = Asset.objects.filter(id=asset_id).first() if asset_id else None
                
                if rule and rule.requires_employee and employee:
                    description = f"{employee.first_name} {employee.last_name} - {rule.name}"
                    metrics = get_billing_metrics(employee, start_date, end_date)
                elif rule and rule.asset_category and asset_source:
                    description = f"[{asset_source.asset_tag}] {asset_source.asset_type.name} - {rule.name}"
                    cal_days = Decimal(str((end_date - start_date).days + 1))
                    metrics = {'cal_days': cal_days, 'cal_worked_days': cal_days, 'work_days': cal_days, 'worked_days': cal_days, 'leaves': Decimal('0.00')}
                else:
                    description = request.POST.get('description', 'Manual Entry')
                    cal_days = Decimal(str((end_date - start_date).days + 1))
                    metrics = {'cal_days': cal_days, 'cal_worked_days': cal_days, 'work_days': cal_days, 'worked_days': cal_days, 'leaves': Decimal('0.00')}

                BillingLineItem.objects.create(
                    worksheet=worksheet, rule_applied=rule, employee=employee, asset_source=asset_source, description=description,
                    quantity=qty, rate_used=rate, start_date=start_date, end_date=end_date,
                    calendar_days=metrics['cal_days'], cal_worked_days=metrics['cal_worked_days'],
                    workable_days=metrics['work_days'], worked_days=metrics['worked_days'], leave_days=metrics['leaves'],
                    is_manual_entry=True if not rule else False
                )
                messages.success(request, "Billing line added.")

            elif 'upload_artifact' in request.POST:
                artifact_file = request.FILES.get('artifact_file')
                artifact_type = request.POST.get('artifact_type')
                if artifact_file and artifact_type:
                    BillingArtifact.objects.create(worksheet=worksheet, file=artifact_file, artifact_type=artifact_type, uploaded_by=request.user)
                    messages.success(request, "Evidence attached successfully.")

            elif 'update_totals' in request.POST:
                override = request.POST.get('override_total')
                # 🛡️ SECURITY FIX: Safe Casting
                worksheet.final_override_total = safe_decimal(override) if override else None
                worksheet.status = request.POST.get('status')
                worksheet.remarks = request.POST.get('remarks')
                
                ex_rate_val = request.POST.get('exchange_rate')
                if ex_rate_val:
                    # 🛡️ SECURITY FIX: Safe Casting
                    worksheet.exchange_rate = safe_decimal(ex_rate_val, default='1.0000')
                    
                if config and config.currency == 'USD': 
                    worksheet.exchange_rate = Decimal('1.0000')
                messages.success(request, "Worksheet state & status updated.")

            total = worksheet.line_items.aggregate(t=Sum('line_total'))['t'] or Decimal('0.00')
            worksheet.system_calculated_total = total
            
            final_local = worksheet.final_override_total if worksheet.final_override_total is not None else total
            
            ex_rate = Decimal(str(worksheet.exchange_rate)) if worksheet.exchange_rate else Decimal('1.0000')
            if ex_rate > Decimal('0'): 
                worksheet.base_usd_total = final_local / ex_rate
            else: 
                worksheet.base_usd_total = final_local
                
            worksheet.save(update_fields=['system_calculated_total', 'final_override_total', 'status', 'remarks', 'exchange_rate', 'base_usd_total'])
            
            return redirect('worksheet_detail', worksheet_id=worksheet.id)

    total = worksheet.line_items.aggregate(t=Sum('line_total'))['t'] or Decimal('0.00')
    final_local = worksheet.final_override_total if worksheet.final_override_total is not None else total
    ex_rate = Decimal(str(worksheet.exchange_rate)) if worksheet.exchange_rate else Decimal('1.0000')
    calc_usd = final_local / ex_rate if ex_rate > Decimal('0') else final_local
    
    if worksheet.system_calculated_total != total or worksheet.base_usd_total != calc_usd:
        worksheet.system_calculated_total, worksheet.base_usd_total = total, calc_usd
        worksheet.save(update_fields=['system_calculated_total', 'base_usd_total'])

    ordered_lines = worksheet.line_items.select_related('rule_applied', 'employee').order_by('rule_applied__name', 'employee__first_name')
    
    artifacts = worksheet.artifacts.select_related('uploaded_by').order_by('-uploaded_at')
    latest_invoice = artifacts.filter(artifact_type='FINAL_INVOICE').first()

    tpl_client = EmailTemplate.objects.filter(template_type='CLIENT_APPROVAL').first()
    tpl_finance = EmailTemplate.objects.filter(template_type='FINANCE_PUSH').first()
    tpl_invoice = EmailTemplate.objects.filter(template_type='CLIENT_INVOICE').first()

    default_client_subject = tpl_client.subject if tpl_client else f"{{client_name}} - Billing Inputs Approval ({{billing_month}})"
    default_client_body = tpl_client.body_text if tpl_client else f"Hi {{client_name}} Team,\n\nPlease find the billing inputs attached for the month of {{billing_month}}.\n\nRequesting you to kindly approve the billing inputs.\n\nThanks,\n{{sender_name}}"
    
    default_finance_subject = tpl_finance.subject if tpl_finance else f"Invoice Request: {{project_name}} ({{billing_month}})"
    default_finance_body = tpl_finance.body_text if tpl_finance else f"Hi Finance Team,\n\nClient approval has been received for {{project_name}}. Please find all approved inputs and timesheets attached.\n\nKindly generate the draft invoice.\n\nThanks,\n{{sender_name}}"

    default_invoice_subject = tpl_invoice.subject if tpl_invoice else f"Invoice Attached: {{project_name}} ({{billing_month}})"
    default_invoice_body = tpl_invoice.body_text if tpl_invoice else f"Hi {{client_name}} Team,\n\nPlease find your final invoice attached for the month of {{billing_month}}.\n\nThanks,\n{{sender_name}}"

    client_pocs = list(project.client_pocs.all())
    client_to_email = client_pocs[0].email if client_pocs else ""
    
    cc_list = [p.email for p in client_pocs[1:] if p.email]
    if project.internal_poc and getattr(project.internal_poc, 'email', None):
        cc_list.append(project.internal_poc.email)
        
    client_cc_email = ", ".join(cc_list)

    back_url = request.GET.get('next')
    if not back_url:
        back_url = f"/billing/run/?month={month_start_date.strftime('%Y-%m')}"

    return render(request, 'billing/worksheet_detail.html', {
        'worksheet': worksheet, 'config': config, 'rules': rules, 'allocations': allocations,
        'asset_allocations': asset_allocations,
        'month_start_str': month_start_date.strftime('%Y-%m-%d'),
        'month_end_str': month_end_date.strftime('%Y-%m-%d'),
        'line_items': ordered_lines,
        'artifacts': artifacts,
        'latest_invoice': latest_invoice,
        'artifact_types': BillingArtifact.ArtifactChoices.choices,
        'status_choices': BillingWorksheet.StatusChoices.choices,
        
        'client_sub': default_client_subject, 'client_body': default_client_body,
        'finance_sub': default_finance_subject, 'finance_body': default_finance_body,
        'invoice_sub': default_invoice_subject, 'invoice_body': default_invoice_body,
        
        'client_to_email': client_to_email,
        'client_cc_email': client_cc_email,
        'back_url': back_url,
        'can_edit': can_edit
    })


@login_required
def email_settings_dashboard(request):
    access_level = get_billing_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to modify email templates.")

    templates = EmailTemplate.objects.all()
    if request.method == 'POST':
        template_id = request.POST.get('template_id')
        if template_id:
            tpl = EmailTemplate.objects.get(id=template_id)
            tpl.subject = request.POST.get('subject')
            tpl.body_text = request.POST.get('body_text')
            tpl.save()
            messages.success(request, f"Template '{tpl.get_template_type_display()}' updated successfully!")
        return redirect('email_settings')
    return render(request, 'billing/email_settings.html', {'templates': templates})