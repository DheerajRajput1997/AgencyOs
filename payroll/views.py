# C:\Users\dharminder.singh\Documents\AgencyOS\payroll\views.py

import datetime
from decimal import Decimal, InvalidOperation
import openpyxl
from openpyxl.styles import Font, PatternFill
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction

from .models import (
    PayrollRun, PayStatement, VendorReconciliation, CompensationProfile, 
    SalaryComponentMaster, EmployeeSalaryComponent, SalaryStructureTemplate, TemplateComponent,
    TenantPayrollConfiguration
)
from employees.models import Employee
from .services import generate_draft_payroll
from core.mixins import check_module_access, get_scoped_queryset

def get_payroll_access_level(user):
    if user.is_superuser:
        return 'full'
    try:
        from management.models import UserModulePermission
        perm = UserModulePermission.objects.get(user=user, module_name='payroll')
        return perm.access_level
    except Exception:
        return 'none'

def safe_decimal(value, default='0.00'):
    if value is None: return Decimal(default)
    try:
        cleaned = str(value).strip().replace(',', '').replace('₹', '').replace('$', '')
        if not cleaned: return Decimal(default)
        return Decimal(cleaned)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)

# ==========================================================
# SMART COMPONENTS ENGINE (BULK ASSIGN ONLY)
# ==========================================================

@login_required
def smart_components_dashboard(request):
    """Handles the massive dynamic table and bulk assignments."""
    check_module_access(request, 'payroll')
    access_level = get_payroll_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to manage Bulk Salary Templates.")

    job_type_filter = request.GET.get('job_type', '')
    masters = SalaryComponentMaster.objects.all().order_by('order', 'name')
    all_employees = get_scoped_queryset(request, Employee.objects.all(), 'employees').filter(status='ACTIVE')
    
    assign_templates = SalaryStructureTemplate.objects.none()
    employees_list = []

    if job_type_filter:
        assign_templates = SalaryStructureTemplate.objects.filter(target_job_type=job_type_filter).order_by('name')
        qs = all_employees.filter(job_type=job_type_filter).select_related(
            'compensation_profile', 'compensation_profile__current_template'
        ).prefetch_related('compensation_profile__salary_components').order_by('first_name')
        
        # Build dynamic array for the frontend table
        for emp in qs:
            comp_dict = {}
            template_name = "Custom / None"
            if hasattr(emp, 'compensation_profile'):
                if emp.compensation_profile.current_template:
                    template_name = emp.compensation_profile.current_template.name
                
                for comp in emp.compensation_profile.salary_components.all():
                    if comp.effective_to is None:
                        comp_dict[comp.component_id] = comp.monthly_amount
            
            dynamic_cols = [comp_dict.get(m.id, Decimal('0.00')) for m in masters]
            
            employees_list.append({
                'id': emp.id,
                'first_name': emp.first_name,
                'last_name': emp.last_name,
                'employee_id': emp.employee_id,
                'currency': emp.currency,
                'monthly_ctc': emp.monthly_ctc,
                'applied_template': template_name,
                'dynamic_cols': dynamic_cols
            })

    if request.method == 'POST' and 'assign_template' in request.POST:
        with transaction.atomic():
            template_id = request.POST.get('template_id')
            effective_date_str = request.POST.get('effective_date')
            emp_ids = request.POST.getlist('employee_ids')
            current_job_type = request.POST.get('current_job_type', '')
            
            if not template_id or not effective_date_str or not emp_ids:
                messages.error(request, "Please select a Template, Effective Date, and at least one Employee.")
                return redirect(f"/payroll/smart-components/?job_type={current_job_type}")
            
            effective_date = datetime.datetime.strptime(effective_date_str, '%Y-%m-%d').date()
            template = get_object_or_404(SalaryStructureTemplate, id=template_id)
            template_comps = template.components.all()
            
            success_count = 0
            for emp_id in emp_ids:
                employee = all_employees.filter(id=emp_id, job_type=template.target_job_type).first()
                if not employee: continue
                
                profile, _ = CompensationProfile.objects.get_or_create(employee=employee, defaults={'base_rate': employee.monthly_ctc})
                
                EmployeeSalaryComponent.objects.filter(profile=profile, effective_to__isnull=True).update(
                    effective_to=effective_date - datetime.timedelta(days=1)
                )
                
                # 🛡️ Link Template to Profile
                profile.current_template = template
                profile.save(update_fields=['current_template'])
                
                id_mapping = {}
                for t_comp in template_comps:
                    monthly_val = t_comp.flat_amount if t_comp.calculation_type == 'FIXED' else Decimal('0.00')
                    new_comp = EmployeeSalaryComponent.objects.create(
                        profile=profile, component=t_comp.component, effective_from=effective_date,
                        calculation_type=t_comp.calculation_type, percentage_value=t_comp.percentage_value,
                        monthly_amount=monthly_val
                    )
                    id_mapping[t_comp.component.id] = new_comp
                    
                for new_comp in profile.salary_components.filter(effective_to__isnull=True):
                    t_comp = template_comps.filter(component=new_comp.component).first()
                    if t_comp and t_comp.depends_on_master and t_comp.depends_on_master.id in id_mapping:
                        new_comp.depends_on = id_mapping[t_comp.depends_on_master.id]
                        new_comp.save(update_fields=['depends_on'])
                        
                    if new_comp.calculation_type == 'PERCENTAGE_CTC':
                        new_comp.monthly_amount = (profile.base_rate * new_comp.percentage_value) / Decimal('100.00')
                        new_comp.save(update_fields=['monthly_amount'])
                        
                for new_comp in profile.salary_components.filter(effective_to__isnull=True).select_related('depends_on'):
                    if new_comp.calculation_type == 'PERCENTAGE_COMP' and new_comp.depends_on:
                        new_comp.monthly_amount = (new_comp.depends_on.monthly_amount * new_comp.percentage_value) / Decimal('100.00')
                        new_comp.save(update_fields=['monthly_amount'])
                        
                success_count += 1
                
            messages.success(request, f"Template '{template.name}' applied to {success_count} employees effective {effective_date.strftime('%d-%b-%Y')}.")
            return redirect(f"/payroll/smart-components/?job_type={current_job_type}")

    return render(request, 'payroll/smart_components.html', {
        'assign_templates': assign_templates, 
        'masters': masters, 
        'employees': employees_list,
        'job_type_choices': Employee.JOB_TYPE_CHOICES, 
        'current_job_type': job_type_filter
    })

# ==========================================================
# SMART TEMPLATE MANAGEMENT (BUILD/CLONE/MANAGE)
# ==========================================================

@login_required
def smart_template_management(request):
    check_module_access(request, 'payroll')
    access_level = get_payroll_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to manage Templates.")

    masters = SalaryComponentMaster.objects.all().order_by('order', 'name')
    all_employees = get_scoped_queryset(request, Employee.objects.all(), 'employees').filter(status='ACTIVE')
    all_templates = SalaryStructureTemplate.objects.prefetch_related('components').all().order_by('target_job_type', 'name')

    if request.method == 'POST':
        with transaction.atomic():
            
            if 'create_template' in request.POST:
                template_name = request.POST.get('template_name', '').strip()
                t_job_type = request.POST.get('target_job_type')
                
                if not template_name or not t_job_type:
                    messages.error(request, "Template name and Target Job Type are required.")
                    return redirect('smart_template_management')
                    
                template = SalaryStructureTemplate.objects.create(name=template_name, target_job_type=t_job_type, created_by=request.user)
                
                comp_ids = request.POST.getlist('comp_id[]')
                calc_types = request.POST.getlist('calc_type[]')
                perc_vals = request.POST.getlist('perc_val[]')
                dep_ids = request.POST.getlist('dep_id[]')
                
                for i in range(len(comp_ids)):
                    if not comp_ids[i]: continue
                    master_comp = SalaryComponentMaster.objects.get(id=comp_ids[i])
                    dep_val = dep_ids[i] if i < len(dep_ids) else ""
                    dep_master = SalaryComponentMaster.objects.get(id=dep_val) if dep_val else None
                    
                    c_type = calc_types[i]
                    val = safe_decimal(perc_vals[i])
                    flat_amt = val if c_type == 'FIXED' else Decimal('0.00')
                    perc_amt = val if c_type != 'FIXED' else Decimal('0.00')
                    
                    TemplateComponent.objects.create(
                        template=template, component=master_comp, calculation_type=c_type,
                        percentage_value=perc_amt, flat_amount=flat_amt, depends_on_master=dep_master
                    )
                messages.success(request, f"Template '{template_name}' successfully created for {t_job_type}.")
                return redirect('smart_template_management')

            elif 'clone_employee' in request.POST:
                emp_id_to_clone = request.POST.get('clone_emp_id')
                new_template_name = request.POST.get('clone_template_name', '').strip()
                
                if not emp_id_to_clone or not new_template_name:
                    messages.error(request, "Employee selection and Template Name are required to clone.")
                    return redirect('smart_template_management')
                    
                source_emp = all_employees.filter(id=emp_id_to_clone).first()
                if not source_emp or not hasattr(source_emp, 'compensation_profile'):
                    messages.error(request, "Invalid employee or no compensation profile found.")
                    return redirect('smart_template_management')
                
                source_comps = source_emp.compensation_profile.salary_components.filter(effective_to__isnull=True)
                if not source_comps.exists():
                    messages.error(request, f"{source_emp.first_name} has an empty salary structure. Cannot clone.")
                    return redirect('smart_template_management')
                    
                t_job_type = source_emp.job_type
                template = SalaryStructureTemplate.objects.create(name=new_template_name, target_job_type=t_job_type, created_by=request.user)
                
                for s_comp in source_comps:
                    dep_master = s_comp.depends_on.component if s_comp.depends_on else None
                    flat_amt = s_comp.monthly_amount if s_comp.calculation_type == 'FIXED' else Decimal('0.00')
                    perc_amt = s_comp.percentage_value if s_comp.calculation_type != 'FIXED' else Decimal('0.00')
                    
                    TemplateComponent.objects.create(
                        template=template, component=s_comp.component, calculation_type=s_comp.calculation_type,
                        percentage_value=perc_amt, flat_amount=flat_amt, depends_on_master=dep_master
                    )
                    
                messages.success(request, f"Successfully cloned structure from {source_emp.first_name} into new Template: '{new_template_name}'.")
                return redirect('smart_template_management')

    return render(request, 'payroll/smart_template_management.html', {
        'all_templates': all_templates, 
        'masters': masters, 
        'all_employees': all_employees, 
        'job_type_choices': Employee.JOB_TYPE_CHOICES
    })

@login_required
def smart_template_edit(request, template_id):
    check_module_access(request, 'payroll')
    access_level = get_payroll_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to manage Templates.")

    template = get_object_or_404(SalaryStructureTemplate, id=template_id)
    masters = SalaryComponentMaster.objects.all().order_by('order', 'name')

    if request.method == 'POST':
        with transaction.atomic():
            template_name = request.POST.get('template_name', '').strip()
            target_job_type = request.POST.get('target_job_type')
            
            if not template_name or not target_job_type:
                messages.error(request, "Template name and target category cannot be empty.")
                return redirect('smart_template_edit', template_id=template.id)

            template.name = template_name
            template.target_job_type = target_job_type
            template.save()

            template.components.all().delete()

            comp_ids = request.POST.getlist('comp_id[]')
            calc_types = request.POST.getlist('calc_type[]')
            perc_vals = request.POST.getlist('perc_val[]')
            dep_ids = request.POST.getlist('dep_id[]')
            
            for i in range(len(comp_ids)):
                if not comp_ids[i]: continue
                master_comp = SalaryComponentMaster.objects.get(id=comp_ids[i])
                dep_val = dep_ids[i] if i < len(dep_ids) else ""
                dep_master = SalaryComponentMaster.objects.get(id=dep_val) if dep_val else None
                
                c_type = calc_types[i]
                val = safe_decimal(perc_vals[i])
                flat_amt = val if c_type == 'FIXED' else Decimal('0.00')
                perc_amt = val if c_type != 'FIXED' else Decimal('0.00')
                
                TemplateComponent.objects.create(
                    template=template, component=master_comp, calculation_type=c_type,
                    percentage_value=perc_amt, flat_amount=flat_amt, depends_on_master=dep_master
                )
            
            messages.success(request, f"Template '{template.name}' was successfully updated.")
            return redirect('smart_template_management')

    return render(request, 'payroll/smart_template_edit.html', {
        'template': template, 'masters': masters, 'job_type_choices': Employee.JOB_TYPE_CHOICES
    })

@login_required
def smart_template_delete(request, template_id):
    check_module_access(request, 'payroll')
    access_level = get_payroll_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions.")

    if request.method == 'POST':
        template = get_object_or_404(SalaryStructureTemplate, id=template_id)
        template_name = template.name
        template.delete()
        messages.success(request, f"Template '{template_name}' deleted. Note: Active employees using this structure are unaffected.")
        return redirect('smart_template_management')
    
    return redirect('smart_template_management')

# ==========================================================
# PAYROLL DASHBOARD & STATEMENT VIEWS
# ==========================================================

@login_required
def payroll_dashboard(request):
    check_module_access(request, 'payroll')
    access_level = get_payroll_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view the Payroll Module.")

    can_edit = access_level in ['edit', 'full']

    if request.method == 'POST' and 'generate_run' in request.POST:
        if not can_edit:
            raise PermissionDenied("You require Edit/Full permissions to generate payroll runs.")
        try:
            month_str = request.POST.get('run_month')
            year, month = map(int, month_str.split('-'))
            run = generate_draft_payroll(year, month, request.user)
            messages.success(request, f"Successfully generated Draft Payroll for {run.run_month.strftime('%B %Y')}")
            return redirect('payroll_run_detail', run_id=run.id)
        except Exception as e:
            messages.error(request, f"Error generating payroll: {str(e)}")
            return redirect('payroll_dashboard')

    runs = PayrollRun.objects.all().order_by('-run_month')
    return render(request, 'payroll/dashboard.html', {
        'runs': runs, 'current_month': datetime.date.today().strftime('%Y-%m'), 'can_edit': can_edit
    })

@login_required
def payroll_run_detail(request, run_id):
    check_module_access(request, 'payroll')
    access_level = get_payroll_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view the Payroll Module.")

    can_edit = access_level in ['edit', 'full']
    payroll_run = get_object_or_404(PayrollRun, id=run_id)
    statements = payroll_run.statements.select_related('employee__compensation_profile').all()
    vendor_recons = VendorReconciliation.objects.filter(payroll_run=payroll_run)

    if request.method == 'POST' and 'lock_payroll' in request.POST:
        if not can_edit:
            raise PermissionDenied("You require Edit/Full permissions to lock payroll runs.")
        if payroll_run.status == 'DRAFT':
            payroll_run.status = 'PROCESSED'
            payroll_run.locked_at = datetime.datetime.now()
            payroll_run.save()
            messages.success(request, "Payroll Run Locked and Processed. Payslips are now available.")
        return redirect('payroll_run_detail', run_id=payroll_run.id)

    return render(request, 'payroll/run_detail.html', {
        'run': payroll_run, 'statements': statements, 'vendor_recons': vendor_recons, 'can_edit': can_edit
    })

@login_required
def export_payroll_excel(request, run_id):
    check_module_access(request, 'payroll')
    access_level = get_payroll_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to export sensitive payroll data.")

    run = get_object_or_404(PayrollRun, id=run_id)
    statements = run.statements.select_related('employee__compensation_profile').all()

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename=Payroll_{run.run_month.strftime("%b_%Y")}.xlsx'

    wb = openpyxl.Workbook()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="343A40", end_color="343A40", fill_type="solid")

    ws_fte = wb.active
    ws_fte.title = "Monthly FTE Payroll"
    fte_headers = [
        'Emp Code', 'Name', 'Email', 'Bank Name', 'Account No', 'IFSC', 
        'Total Days', 'LWP', 'Paid Days', 'Base CTC', 'Gross Earnings', 'Total Deductions', 'Net Payable',
        'Earnings Breakdown (JSON)', 'Deductions Breakdown (JSON)'
    ]
    ws_fte.append(fte_headers)
    
    for cell in ws_fte[1]:
        cell.font = header_font
        cell.fill = header_fill

    for stmt in statements.filter(employee__compensation_profile__pay_basis='MONTHLY'):
        try:
            total_deductions = sum(float(v) for v in stmt.deductions_breakdown.values())
        except (ValueError, TypeError, AttributeError):
            total_deductions = 0.0

        ws_fte.append([
            stmt.employee.employee_id, f"{stmt.employee.first_name} {stmt.employee.last_name}",
            stmt.employee.email, stmt.employee.bank_name, stmt.employee.account_number, stmt.employee.ifsc_code,
            30, float(stmt.unpaid_leave_days), float(stmt.total_paid_days),
            float(stmt.employee.compensation_profile.base_rate),
            float(stmt.final_gross_pay), float(total_deductions), float(stmt.net_payable),
            str(stmt.earnings_breakdown), str(stmt.deductions_breakdown)
        ])

    ws_hourly = wb.create_sheet(title="Hourly Contractors")
    hourly_headers = ['Emp Code', 'Name', 'Email', 'Bank Name', 'Account No', 'IFSC', 'Total Hours', 'Hourly Rate', 'Gross Pay', 'Net Payable']
    ws_hourly.append(hourly_headers)
    for cell in ws_hourly[1]: cell.font, cell.fill = header_font, header_fill

    for stmt in statements.filter(employee__compensation_profile__pay_basis='HOURLY'):
        ws_hourly.append([
            stmt.employee.employee_id, f"{stmt.employee.first_name} {stmt.employee.last_name}",
            stmt.employee.email, stmt.employee.bank_name, stmt.employee.account_number, stmt.employee.ifsc_code,
            float(stmt.total_payable_hours), float(stmt.employee.compensation_profile.base_rate),
            float(stmt.final_gross_pay), float(stmt.net_payable)
        ])

    ws_vars = wb.create_sheet(title="Allowances & Variables")
    var_headers = ['Emp Code', 'Name', 'Total Additions', 'Total Deductions', 'Details']
    ws_vars.append(var_headers)
    for cell in ws_vars[1]: cell.font, cell.fill = header_font, header_fill

    for stmt in statements.filter(total_variable_additions__gt=0) | statements.filter(total_variable_deductions__gt=0):
        ws_vars.append([
            stmt.employee.employee_id, f"{stmt.employee.first_name} {stmt.employee.last_name}",
            float(stmt.total_variable_additions), float(stmt.total_variable_deductions), "Check Admin Panel for details"
        ])

    wb.save(response)
    return response

# =====================================================================
# --- GLOBAL PAYROLL SETTINGS HUB ---
# =====================================================================

@login_required
def payroll_settings(request):
    """Secure dashboard for Tenant Admins to configure country-specific statutory rules."""
    check_module_access(request, 'payroll')
    access_level = get_payroll_access_level(request.user)
    
    # 🛡️ SECURITY: Only full admins can change global tax structures
    if access_level != 'full' and not request.user.is_superuser:
        raise PermissionDenied("You require Full Administrator permissions to alter Global Payroll Settings.")
        
    config, created = TenantPayrollConfiguration.objects.get_or_create(id=1)
    
    if request.method == 'POST':
        with transaction.atomic():
            # Standard Configuration
            config.prorate_earnings_by_lwp = request.POST.get('prorate_earnings_by_lwp') == 'on'
            config.prorate_deductions_by_lwp = request.POST.get('prorate_deductions_by_lwp') == 'on'
            
            # Country & Mode Selection
            operating_country = request.POST.get('operating_country', 'INDIA')
            config.epf_calculation_mode = request.POST.get('epf_calculation_mode', 'FIXED_WAGE_CEILING')
            
            # Statutory Values
            config.epf_wage_ceiling = safe_decimal(request.POST.get('epf_wage_ceiling'), config.epf_wage_ceiling)
            config.epf_employee_percentage = safe_decimal(request.POST.get('epf_employee_percentage'), config.epf_employee_percentage)
            
            config.save()
            messages.success(request, f"Global Payroll Configuration successfully updated for {operating_country}.")
            return redirect('payroll_settings')
            
    return render(request, 'payroll/payroll_settings.html', {
        'config': config
    })