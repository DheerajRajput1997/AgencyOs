# C:\Users\dharminder.singh\Documents\AgencyOS\employees\views.py

import csv
import datetime
from decimal import Decimal, InvalidOperation
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, ProtectedError
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.utils.timezone import now
from django.db import transaction, connection
from django.core.exceptions import PermissionDenied

# --- EXCEL & MATH IMPORTS ---
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from dateutil.relativedelta import relativedelta

# --- AUDIT LOG IMPORTS ---
from django.contrib.admin.models import LogEntry, ADDITION, CHANGE
from django.contrib.contenttypes.models import ContentType

from .models import Employee, AppraisalHistory, Department
from .forms import EmployeeForm, AppraisalForm
from attendance.models import AttendanceSettings

# --- PAYROLL IMPORTS ---
from payroll.models import CompensationProfile, EmployeeSalaryComponent, SalaryComponentMaster

# --- SECURITY IMPORTS ---
from core.mixins import check_module_access, get_scoped_queryset
try:
    from management.models import UserModulePermission
except ImportError:
    UserModulePermission = None

try:
    from clients.models import ProjectAllocation
except ImportError:
    ProjectAllocation = None

# =====================================================================
# --- ARCHITECTURE UTILITIES (Data Sanitization & Custom RBAC) ---
# =====================================================================

def has_custom_perm(user, perm_name):
    if user.is_superuser: return True
    if not UserModulePermission: return False
    try:
        perm = UserModulePermission.objects.get(user=user, module_name=perm_name)
        return perm.access_level in ['view', 'edit', 'full']
    except UserModulePermission.DoesNotExist:
        return False

def safe_decimal(value, default='0.00'):
    if value is None: return Decimal(default)
    try:
        cleaned = str(value).strip().replace(',', '').replace('₹', '').replace('$', '')
        if not cleaned: return Decimal(default)
        return Decimal(cleaned)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)

def heal_sqlite_decimals():
    with connection.cursor() as cursor:
        tables = [
            ('payroll_employeesalarycomponent', ['percentage_value', 'monthly_amount', 'annual_amount']),
            ('payroll_compensationprofile', ['base_rate']),
            ('employees_employee', ['monthly_ctc', 'hourly_rate', 'bonus_amount', 'annual_ctc', 'offered_ctc', 'offered_monthly_ctc', 'offered_annual_ctc'])
        ]
        for table, cols in tables:
            for col in cols:
                try: cursor.execute(f"UPDATE {table} SET {col} = '0.00' WHERE {col} = '' OR {col} IS NULL")
                except Exception: pass 

def get_safe_redirect(request, default='employee_list'):
    next_url = request.POST.get('next', request.META.get('HTTP_REFERER'))
    if next_url:
        return next_url
    return default

# =====================================================================
# --- EMPLOYEE CORE VIEWS ---
# =====================================================================

@login_required
def employee_list(request):
    check_module_access(request, 'employees')
    can_view_financials = has_custom_perm(request.user, 'view_financials')
    can_use_bulk_tools = has_custom_perm(request.user, 'use_bulk_tools')
    
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')

    employees_qs = get_scoped_queryset(request, Employee.objects.all(), 'employees').order_by('-joining_date')
    
    if search_query:
        employees_qs = employees_qs.filter(
            Q(first_name__icontains=search_query) | Q(last_name__icontains=search_query) |
            Q(employee_id__icontains=search_query) | Q(email__icontains=search_query)
        )

    if status_filter:
        employees_qs = employees_qs.filter(status=status_filter)

    paginator = Paginator(employees_qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    context = {
        'employees': page_obj, 'page_obj': page_obj, 'search': search_query,
        'current_status': status_filter, 'total_count': employees_qs.count(),
        'active_count': employees_qs.filter(status='ACTIVE').count(),
        'bench_count': employees_qs.filter(status='BENCH').count(),
        'can_view_financials': can_view_financials, 'can_use_bulk_tools': can_use_bulk_tools,
    }
    return render(request, 'employees/list.html', context)

@login_required
def employee_detail(request, id):
    check_module_access(request, 'employees')
    scoped_qs = get_scoped_queryset(request, Employee.objects.all(), 'employees')
    employee = get_object_or_404(scoped_qs, id=id)
    can_view_financials = has_custom_perm(request.user, 'view_financials')
    
    appraisals = employee.appraisals.all().order_by('-appraisal_date', '-id')
    projects = ProjectAllocation.objects.filter(employee=employee, active=True) if ProjectAllocation else []

    if request.method == 'POST' and 'add_appraisal' in request.POST:
        if not can_view_financials: raise PermissionDenied("Cannot add appraisals without financial access.")
        check_module_access(request, 'employees', requires_edit=True)
        app_form = AppraisalForm(request.POST)
        if app_form.is_valid():
            new_appraisal = app_form.save(commit=False)
            new_appraisal.employee = employee
            new_appraisal.save() 
            messages.success(request, "Appraisal Added & Salary Updated Successfully!")
            return redirect('employee_detail', id=id)
        else:
            messages.error(request, "Error saving appraisal. Please check the fields.")
    else:
        app_form = AppraisalForm(initial={
            'previous_salary_type': employee.salary_type, 'previous_monthly_ctc': employee.monthly_ctc,
            'previous_hourly_rate': employee.hourly_rate, 'new_salary_type': employee.salary_type,
            'new_monthly_ctc': employee.monthly_ctc, 'new_hourly_rate': employee.hourly_rate,
            'new_bonus_type': employee.bonus_type, 'new_bonus_amount': employee.bonus_amount,
        })

    return render(request, 'employees/detail.html', {
        'employee': employee, 'appraisals': appraisals, 'projects': projects,
        'appraisal_form': app_form, 'can_view_financials': can_view_financials
    })

@login_required
def employee_form(request, id=None):
    if request.method == 'POST' or id is None:
        check_module_access(request, 'employees', requires_edit=True)
    else:
        check_module_access(request, 'employees')

    can_view_financials = has_custom_perm(request.user, 'view_financials')

    if id:
        scoped_qs = get_scoped_queryset(request, Employee.objects.all(), 'employees')
        employee = get_object_or_404(scoped_qs, id=id)
        title = f"Edit: {employee.first_name}"
        old_monthly_ctc = Decimal(str(employee.monthly_ctc))
        try:
            settings = employee.attendance_settings
            initial_data = {
                'is_clockin_mandatory': settings.is_clockin_mandatory, 
                'is_timesheet_mandatory': settings.is_timesheet_mandatory,
                'is_upload_mandatory': getattr(settings, 'is_upload_mandatory', False)
            }
        except AttendanceSettings.DoesNotExist:
            initial_data = {}
    else:
        employee = None
        title = "New Employee"
        old_monthly_ctc = Decimal('0.00')
        initial_data = {}

    if request.method == 'POST':
        if not id:  
            max_users = getattr(getattr(request, 'tenant', None), 'max_users', 999999) 
            current_active = Employee.objects.filter(status='ACTIVE').count()
            if current_active >= max_users:
                messages.error(request, f"🛑 LIMIT REACHED: Your plan only allows {max_users} active employees.")
                return redirect('employee_list')

        form = EmployeeForm(request.POST, instance=employee, can_view_financials=can_view_financials)
        if form.is_valid():
            is_appraisal = request.POST.get('log_as_appraisal') == '1'
            new_monthly_ctc = form.cleaned_data.get('monthly_ctc', Decimal('0.00'))
            
            if not can_view_financials and employee:
                form.instance.monthly_ctc = employee.monthly_ctc
                form.instance.annual_ctc = employee.annual_ctc
                form.instance.hourly_rate = employee.hourly_rate
                form.instance.offered_monthly_ctc = employee.offered_monthly_ctc
                form.instance.salary_type = employee.salary_type
                form.instance.bank_name = employee.bank_name
                form.instance.account_number = employee.account_number
                form.instance.ifsc_code = employee.ifsc_code

            saved_employee = form.save()
            settings, _ = AttendanceSettings.objects.get_or_create(employee=saved_employee)
            
            new_clockin_val = request.POST.get('is_clockin_mandatory') == 'on'
            new_timesheet_val = request.POST.get('is_timesheet_mandatory') == 'on'
            new_upload_val = request.POST.get('is_upload_mandatory') == 'on'
            
            custom_changes = []
            if settings.is_clockin_mandatory != new_clockin_val: custom_changes.append("Clock-in Rule")
            if settings.is_timesheet_mandatory != new_timesheet_val: custom_changes.append("Timesheet Rule")
            if getattr(settings, 'is_upload_mandatory', False) != new_upload_val: custom_changes.append("Timesheet Upload Rule")
                
            settings.is_clockin_mandatory = new_clockin_val
            settings.is_timesheet_mandatory = new_timesheet_val
            settings.is_upload_mandatory = new_upload_val
            settings.save()

            if request.user.is_authenticated:
                if is_appraisal and can_view_financials:
                    AppraisalHistory.objects.create(
                        employee=saved_employee, appraisal_date=now().date(),
                        previous_salary_type=saved_employee.salary_type, previous_monthly_ctc=old_monthly_ctc,
                        previous_hourly_rate=saved_employee.hourly_rate, new_salary_type=saved_employee.salary_type,
                        new_monthly_ctc=new_monthly_ctc, new_hourly_rate=saved_employee.hourly_rate,
                        new_bonus_type=saved_employee.bonus_type, new_bonus_amount=safe_decimal(saved_employee.bonus_amount),
                        comments=request.POST.get('appraisal_comments', 'Record updated and marked as formal appraisal.').strip() or 'Formal Appraisal'
                    )
                else:
                    action_flag = CHANGE if id else ADDITION
                    if id:
                        changed_fields = form.changed_data + custom_changes
                        msg = f"Updated fields: {', '.join(changed_fields)}" if changed_fields else "Record saved (No field changes detected)."
                        msg = (msg[:240] + '...') if len(msg) > 240 else msg
                    else:
                        msg = "Created new employee record."
                        
                    LogEntry.objects.create(
                        user_id=request.user.id, content_type_id=ContentType.objects.get_for_model(Employee).pk,
                        object_id=saved_employee.id, object_repr=str(saved_employee)[:200], action_flag=action_flag,
                        change_message=msg
                    )

            messages.success(request, "Record Saved Successfully!")
            if id: return redirect('employee_detail', id=id)
            return redirect('employee_list')
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = EmployeeForm(instance=employee, initial=initial_data, can_view_financials=can_view_financials)

    audit_logs = LogEntry.objects.filter(content_type=ContentType.objects.get_for_model(Employee), object_id=id).select_related('user').order_by('-action_time')[:15] if id and request.user.is_superuser else []

    return render(request, 'employees/form.html', {
        'form': form, 'title': title, 'audit_logs': audit_logs, 
        'employee': employee, 'can_view_financials': can_view_financials
    })

@login_required
def employee_compensation_edit(request, id):
    check_module_access(request, 'employees', requires_edit=True)
    if not has_custom_perm(request.user, 'view_financials'):
        raise PermissionDenied("You do not have permission to access financial configuration.")
    
    heal_sqlite_decimals()
    scoped_qs = get_scoped_queryset(request, Employee.objects.all(), 'employees')
    employee = get_object_or_404(scoped_qs, id=id)
    
    profile, _ = CompensationProfile.objects.get_or_create(employee=employee, defaults={'base_rate': employee.monthly_ctc})
    other_employees = scoped_qs.exclude(id=employee.id).filter(status='ACTIVE').order_by('first_name')
    
    if request.method == 'POST':
        with transaction.atomic():
            if 'update_profile' in request.POST:
                new_base = safe_decimal(request.POST.get('base_rate', profile.base_rate))
                profile.base_rate = new_base
                profile.save(update_fields=['base_rate'])
                
                employee.monthly_ctc = new_base
                employee.annual_ctc = (new_base * Decimal('12.00')) + safe_decimal(employee.bonus_amount)
                employee.save(update_fields=['monthly_ctc', 'annual_ctc'])
                
                components = profile.salary_components.filter(effective_to__isnull=True)
                for comp in components:
                    calc_type = request.POST.get(f'calc_type_{comp.id}')
                    if calc_type:
                        comp.calculation_type = calc_type
                        raw_val = request.POST.get(f'val_{comp.id}', 0)
                        
                        if calc_type == 'FIXED':
                            comp.monthly_amount = safe_decimal(raw_val)
                            comp.percentage_value = Decimal('0.00')
                            comp.depends_on = None
                        elif calc_type == 'PERCENTAGE_CTC':
                            comp.percentage_value = safe_decimal(raw_val)
                            comp.monthly_amount = (profile.base_rate * comp.percentage_value) / Decimal('100.00')
                            comp.depends_on = None
                        elif calc_type == 'PERCENTAGE_COMP':
                            comp.percentage_value = safe_decimal(raw_val)
                            dep_id = request.POST.get(f'dep_{comp.id}')
                            if dep_id: comp.depends_on_id = dep_id
                        comp.save()

                fresh_components = profile.salary_components.filter(effective_to__isnull=True).select_related('depends_on')
                for comp in fresh_components:
                    if comp.calculation_type == 'PERCENTAGE_COMP' and comp.depends_on:
                        comp.monthly_amount = (comp.depends_on.monthly_amount * comp.percentage_value) / Decimal('100.00')
                        comp.save()

                messages.success(request, "Compensation Profile, Base CTC, and Component Math executed successfully.")

            elif 'apply_template' in request.POST:
                source_emp_id = request.POST.get('source_employee_id')
                if source_emp_id:
                    try:
                        source_emp = scoped_qs.get(id=source_emp_id)
                        source_profile = CompensationProfile.objects.get(employee=source_emp)
                        source_comps = source_profile.salary_components.filter(effective_to__isnull=True)
                        
                        if source_comps.exists():
                            profile.salary_components.filter(effective_to__isnull=True).update(effective_to=now().date() - datetime.timedelta(days=1))
                            
                            id_mapping = {}
                            for s_comp in source_comps:
                                new_comp = EmployeeSalaryComponent.objects.create(
                                    profile=profile, component=s_comp.component, calculation_type=s_comp.calculation_type,
                                    percentage_value=s_comp.percentage_value, monthly_amount=s_comp.monthly_amount,
                                    annual_amount=s_comp.annual_amount, effective_from=now().date()
                                )
                                id_mapping[s_comp.id] = new_comp
                            
                            for s_comp in source_comps:
                                if s_comp.depends_on_id and s_comp.depends_on_id in id_mapping:
                                    new_comp = id_mapping[s_comp.id]
                                    new_comp.depends_on = id_mapping[s_comp.depends_on_id]
                                    new_comp.save()
                                    
                            for new_comp in profile.salary_components.filter(effective_to__isnull=True):
                                if new_comp.calculation_type == 'PERCENTAGE_CTC':
                                    new_comp.monthly_amount = (profile.base_rate * new_comp.percentage_value) / Decimal('100.00')
                                    new_comp.save()
                                    
                            for new_comp in profile.salary_components.filter(effective_to__isnull=True).select_related('depends_on'):
                                if new_comp.calculation_type == 'PERCENTAGE_COMP' and new_comp.depends_on:
                                    new_comp.monthly_amount = (new_comp.depends_on.monthly_amount * new_comp.percentage_value) / Decimal('100.00')
                                    new_comp.save()
                                    
                            messages.success(request, f"Successfully applied active salary structure rules from {source_emp.first_name}.")
                        else:
                            messages.warning(request, "The selected employee has an empty active salary structure. Nothing was copied.")
                    except Employee.DoesNotExist:
                        messages.error(request, "Unauthorized or invalid source employee selection.")
                    except CompensationProfile.DoesNotExist:
                        messages.error(request, "The selected employee has no compensation profile initialized.")

            elif 'create_master_comp' in request.POST:
                new_name = request.POST.get('new_comp_name', '').strip().upper()
                base_type = request.POST.get('new_comp_type', 'EARNING')
                deduction_timing = request.POST.get('deduction_timing', 'PRE')
                final_type = 'DEDUCTION_POST' if base_type == 'DEDUCTION' and deduction_timing == 'POST' else base_type

                if new_name:
                    SalaryComponentMaster.objects.get_or_create(name=new_name, defaults={'component_type': final_type})
                    messages.success(request, f"Master Component '{new_name}' created globally.")
                else:
                    messages.error(request, "Component name cannot be empty.")
            
            elif 'add_comp' in request.POST:
                master_id = request.POST.get('master_id')
                calc_type = request.POST.get('calculation_type')
                amount_val = safe_decimal(request.POST.get('amount_val'))
                dep_id = request.POST.get('depends_on')

                if master_id:
                    master = SalaryComponentMaster.objects.get(id=master_id)
                    EmployeeSalaryComponent.objects.filter(profile=profile, component=master, effective_to__isnull=True).update(effective_to=now().date() - datetime.timedelta(days=1))
                    comp = EmployeeSalaryComponent(profile=profile, component=master, calculation_type=calc_type, effective_from=now().date())
                    
                    if calc_type == 'FIXED':
                        comp.monthly_amount = amount_val
                    elif calc_type == 'PERCENTAGE_CTC':
                        comp.percentage_value = amount_val
                        comp.monthly_amount = (profile.base_rate * amount_val) / Decimal('100.00')
                    elif calc_type == 'PERCENTAGE_COMP':
                        comp.percentage_value = amount_val
                        if dep_id:
                            parent_comp = EmployeeSalaryComponent.objects.filter(id=dep_id, profile=profile, effective_to__isnull=True).first()
                            if parent_comp:
                                comp.depends_on = parent_comp
                                comp.monthly_amount = (parent_comp.monthly_amount * amount_val) / Decimal('100.00')
                    
                    comp.save()
                    messages.success(request, f"Component '{master.name}' actively attached to profile.")

            elif 'delete_comp' in request.POST:
                comp_id = request.POST.get('delete_comp')
                if comp_id:
                    comp = get_object_or_404(EmployeeSalaryComponent, id=comp_id, profile=profile)
                    EmployeeSalaryComponent.objects.filter(depends_on=comp, effective_to__isnull=True).update(depends_on=None, monthly_amount=Decimal('0.00'))
                    comp.delete()
                    messages.success(request, "Component detached successfully.")
                    
            elif 'delete_master_comp' in request.POST:
                master_id = request.POST.get('delete_master_comp')
                if master_id:
                    try:
                        master_to_delete = SalaryComponentMaster.objects.get(id=master_id)
                        master_name = master_to_delete.name
                        master_to_delete.delete()
                        messages.success(request, f"Master Component '{master_name}' permanently deleted.")
                    except ProtectedError:
                        messages.error(request, "⚠️ CANNOT DELETE: This Master Component is currently attached to one or more employee profiles.")
                    except SalaryComponentMaster.DoesNotExist:
                        pass

        return redirect('employee_compensation_edit', id=employee.id)

    components = profile.salary_components.filter(effective_to__isnull=True).select_related('component').order_by('component__order', 'component__name')
    masters = SalaryComponentMaster.objects.exclude(id__in=components.values_list('component_id', flat=True)).order_by('order', 'name')
    all_masters = SalaryComponentMaster.objects.all().order_by('order', 'name')
    
    total_earnings = Decimal('0.00')
    total_deductions = Decimal('0.00')
    total_post_deductions = Decimal('0.00')
    
    for comp in components:
        if comp.component.component_type == 'EARNING': total_earnings += comp.monthly_amount
        elif comp.component.component_type == 'DEDUCTION': total_deductions += comp.monthly_amount
        elif comp.component.component_type == 'DEDUCTION_POST': total_post_deductions += comp.monthly_amount
            
    net_take_home = total_earnings - total_deductions
    net_take_home_annual = net_take_home * Decimal('12.00')
    
    return render(request, 'employees/compensation_form.html', {
        'employee': employee, 'profile': profile, 'components': components, 'masters': masters,
        'all_masters': all_masters, 'other_employees': other_employees, 'total_earnings': total_earnings,
        'total_deductions': total_deductions, 'total_post_deductions': total_post_deductions,
        'net_take_home': net_take_home, 'net_take_home_annual': net_take_home_annual
    })

@login_required
def delete_appraisal(request, id):
    check_module_access(request, 'employees', requires_edit=True)
    if not has_custom_perm(request.user, 'view_financials'):
        raise PermissionDenied("You do not have permission to delete financial records.")
        
    appraisal = get_object_or_404(AppraisalHistory, id=id)
    emp_id = appraisal.employee.id
    appraisal.delete()
    messages.success(request, "Appraisal record deleted.")
    return redirect('employee_detail', id=emp_id)

# =====================================================================
# --- BULK EXPORT / IMPORT ENGINE (DYNAMIC SMART COMPONENT MAPPER) ---
# =====================================================================

def highlight_excel_headers(ws, headers):
    ws.append(headers)
    req_font = Font(color="FFFFFF", bold=True)
    req_fill = PatternFill(start_color="DC3545", end_color="DC3545", fill_type="solid")
    opt_font = Font(color="072942", bold=True)
    opt_fill = PatternFill(start_color="E8F0F2", end_color="E8F0F2", fill_type="solid")
    dynamic_font = Font(color="FFFFFF", bold=True)
    dynamic_fill = PatternFill(start_color="286070", end_color="286070", fill_type="solid")
    
    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_num)
        if header.startswith("*"): cell.font, cell.fill = req_font, req_fill
        elif header.startswith("[COMP]"): cell.font, cell.fill = dynamic_font, dynamic_fill
        else: cell.font, cell.fill = opt_font, opt_fill

def clean_excel_date_strict(val, col_name, row_idx):
    if not val or str(val).strip() == "": return None
    if isinstance(val, datetime.datetime): return val.date()
    if isinstance(val, datetime.date): return val
    try: return datetime.datetime.strptime(str(val).strip(), "%Y-%m-%d").date()
    except ValueError: raise ValueError(f"In column '{col_name}', only YYYY-MM-DD format is allowed. Invalid date in line {row_idx}.")

@login_required
def bulk_employee_export(request):
    if not has_custom_perm(request.user, 'use_bulk_tools'): raise PermissionDenied("You do not have permission to use bulk tools.")
        
    can_view_financials = has_custom_perm(request.user, 'view_financials')
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees_Master"
    
    base_headers = [
        "*Employee ID", "*First Name", "Last Name", "*Official Email", "Personal Email", 
        "*Phone", "DOB (YYYY-MM-DD)", "Address", "Job Type", "Designation", "Department", 
        "Manager ID", "Joining Date (YYYY-MM-DD)", "Exit Date", "Status (ACTIVE/BENCH/EXIT)", 
        "Billable (TRUE/FALSE)", "Shift Timing", "Laptop Serial", "Access Card", "Vendiman ID", 
        "Clock-in Mandatory (TRUE/FALSE)", "Timesheet Mandatory (TRUE/FALSE)"
    ]
    finance_headers = [
        "Salary Type", "Currency", "Offered Monthly CTC", "Hourly Rate", 
        "Monthly CTC", "Bonus Type", "Bonus Amount", "Bank Name", "Account Number", "IFSC Code"
    ]
    
    headers = list(base_headers)
    masters = SalaryComponentMaster.objects.all().order_by('order', 'name')
    
    if can_view_financials:
        headers.extend(finance_headers)
        for m in masters: headers.append(f"[COMP] {m.name}")
            
    highlight_excel_headers(ws, headers)
    
    employees_qs = get_scoped_queryset(request, Employee.objects.all(), 'employees').select_related(
        'department', 'manager', 'compensation_profile'
    ).prefetch_related('compensation_profile__salary_components__component')
    
    for emp in employees_qs:
        row = [
            emp.employee_id, emp.first_name, emp.last_name, emp.email, emp.personal_email, emp.phone,
            str(emp.dob) if emp.dob else "", emp.current_address, emp.job_type, emp.designation, 
            emp.department.name if emp.department else "", emp.manager.employee_id if emp.manager else "",
            str(emp.joining_date) if emp.joining_date else "", str(emp.exit_date) if emp.exit_date else "", 
            emp.status, str(emp.is_billable).upper(), emp.shift_timing, emp.laptop_serial, emp.access_card_serial, 
            emp.vendiman_id, str(emp.is_clockin_mandatory).upper(), str(emp.is_timesheet_mandatory).upper()
        ]
        
        if can_view_financials:
            row.extend([
                emp.salary_type, emp.currency, float(emp.offered_monthly_ctc), float(emp.hourly_rate),
                float(emp.monthly_ctc), emp.bonus_type, float(emp.bonus_amount), emp.bank_name, 
                emp.account_number, emp.ifsc_code
            ])
            comp_dict = {}
            if hasattr(emp, 'compensation_profile'):
                active_comps = emp.compensation_profile.salary_components.filter(effective_to__isnull=True)
                for ec in active_comps: comp_dict[ec.component.name] = float(ec.monthly_amount)
            for m in masters: row.append(comp_dict.get(m.name, 0.0))
                
        ws.append(row)
        
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="Employee_Master_{now().strftime("%Y%m%d")}.xlsx"'
    wb.save(response)
    return response

@login_required
def bulk_employee_import(request):
    if not has_custom_perm(request.user, 'use_bulk_tools'): raise PermissionDenied("You do not have permission to use bulk tools.")
        
    can_view_financials = has_custom_perm(request.user, 'view_financials')

    if request.method == 'POST' and request.FILES.get('excel_file'):
        wb = load_workbook(request.FILES['excel_file'], data_only=True)
        ws = wb.active
        
        errors = []
        success_count = 0
        max_users = getattr(getattr(request, 'tenant', None), 'max_users', 999999)
        current_active = Employee.objects.filter(status='ACTIVE').count()
        
        header_row = None
        for r in ws.iter_rows(min_row=1, max_row=1, values_only=True):
            header_row = r; break
            
        if not header_row:
            messages.error(request, "Excel file appears to be empty.")
            return redirect('employee_list')
            
        col_map = {str(name).strip(): idx for idx, name in enumerate(header_row) if name}
        
        def get_val(row_data, col_name, default=""):
            if col_name in col_map:
                val = row_data[col_map[col_name]]
                return val if val is not None else default
            return default
        
        try:
            with transaction.atomic():
                for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                    emp_id = get_val(row, "*Employee ID")
                    first_name = get_val(row, "*First Name")
                    email = get_val(row, "*Official Email")
                    phone = get_val(row, "*Phone")
                    
                    if not emp_id and not email: continue 
                        
                    row_errors = []
                    is_new_employee = not Employee.objects.filter(employee_id=str(emp_id).strip()).exists()
                    if is_new_employee and (current_active + success_count) >= max_users:
                        row_errors.append(f"🛑 PLAN LIMIT REACHED: Cannot add '{emp_id}'. Your plan limits you to {max_users} active employees.")
                    
                    if not emp_id: row_errors.append(f"In column Employee ID: Data is missing in line {row_idx}.")
                    if not first_name: row_errors.append(f"In column First Name: Data is missing in line {row_idx}.")
                    if not email: row_errors.append(f"In column Official Email: Data is missing in line {row_idx}.")
                    if not phone: row_errors.append(f"In column Phone: Data is missing in line {row_idx}.")

                    clean_dob, clean_joining, clean_exit = None, None, None
                    try: clean_dob = clean_excel_date_strict(get_val(row, "DOB (YYYY-MM-DD)"), "DOB", row_idx)
                    except ValueError as e: row_errors.append(str(e))
                    try: clean_joining = clean_excel_date_strict(get_val(row, "Joining Date (YYYY-MM-DD)"), "Joining Date", row_idx)
                    except ValueError as e: row_errors.append(str(e))
                    try: clean_exit = clean_excel_date_strict(get_val(row, "Exit Date"), "Exit Date", row_idx)
                    except ValueError as e: row_errors.append(str(e))
                    
                    dept_name = str(get_val(row, "Department")).strip()
                    dept = None
                    if dept_name: dept, _ = Department.objects.get_or_create(name=dept_name)
                    
                    mgr_id = str(get_val(row, "Manager ID")).strip()
                    manager = None
                    if mgr_id:
                        try: manager = Employee.objects.get(employee_id=mgr_id)
                        except Employee.DoesNotExist: row_errors.append(f"Invalid Manager ID '{mgr_id}' in line {row_idx}.")

                    offered_ctc = safe_decimal(get_val(row, "Offered Monthly CTC", "0.00"))
                    hr_rate = safe_decimal(get_val(row, "Hourly Rate", "0.00"))
                    m_ctc = safe_decimal(get_val(row, "Monthly CTC", "0.00"))
                    bonus_amt = safe_decimal(get_val(row, "Bonus Amount", "0.00"))

                    if row_errors:
                        errors.extend(row_errors)
                        continue

                    defaults_dict = {
                        'first_name': str(first_name).strip(), 'last_name': str(get_val(row, "Last Name")).strip(),
                        'email': str(email).strip(), 'personal_email': str(get_val(row, "Personal Email")).strip(),
                        'phone': str(phone).strip(), 'dob': clean_dob, 'current_address': str(get_val(row, "Address")).strip(),
                        'job_type': str(get_val(row, "Job Type", "FTE")).strip(), 'designation': str(get_val(row, "Designation", "TBD")).strip(),
                        'department': dept, 'manager': manager, 'joining_date': clean_joining, 'exit_date': clean_exit,
                        'status': str(get_val(row, "Status (ACTIVE/BENCH/EXIT)", "ACTIVE")).upper().strip(),
                        'is_billable': str(get_val(row, "Billable (TRUE/FALSE)")).strip().upper() == 'TRUE',
                        'shift_timing': str(get_val(row, "Shift Timing", "General Shift (9-6)")).strip(),
                        'laptop_serial': str(get_val(row, "Laptop Serial")).strip(), 'access_card_serial': str(get_val(row, "Access Card")).strip(),
                        'vendiman_id': str(get_val(row, "Vendiman ID")).strip(),
                        'is_clockin_mandatory': str(get_val(row, "Clock-in Mandatory (TRUE/FALSE)", "TRUE")).strip().upper() == 'TRUE',
                        'is_timesheet_mandatory': str(get_val(row, "Timesheet Mandatory (TRUE/FALSE)", "TRUE")).strip().upper() == 'TRUE',
                    }

                    if can_view_financials:
                        defaults_dict.update({
                            'salary_type': str(get_val(row, "Salary Type", "Monthly")).strip(), 'currency': str(get_val(row, "Currency", "INR")).strip(),
                            'offered_monthly_ctc': offered_ctc, 'hourly_rate': hr_rate, 'monthly_ctc': m_ctc,
                            'bonus_type': str(get_val(row, "Bonus Type")).strip(), 'bonus_amount': bonus_amt,
                            'bank_name': str(get_val(row, "Bank Name")).strip(), 'account_number': str(get_val(row, "Account Number")).strip(),
                            'ifsc_code': str(get_val(row, "IFSC Code")).strip()
                        })

                    employee_obj, created = Employee.objects.update_or_create(employee_id=str(emp_id).strip(), defaults=defaults_dict)
                    
                    settings, _ = AttendanceSettings.objects.get_or_create(employee=employee_obj)
                    settings.is_clockin_mandatory = defaults_dict['is_clockin_mandatory']
                    settings.is_timesheet_mandatory = defaults_dict['is_timesheet_mandatory']
                    settings.save()

                    if can_view_financials:
                        worker_type_map = {'FTE': 'FTE', 'Freelance': 'FREELANCER', 'Contractual': 'CONTRACTOR', 'Vendor': 'VENDOR', 'Remote': 'CONTRACTOR'}
                        profile, _ = CompensationProfile.objects.update_or_create(
                            employee=employee_obj,
                            defaults={
                                'pay_basis': 'MONTHLY' if employee_obj.salary_type == 'Monthly' else 'HOURLY',
                                'currency': employee_obj.currency, 'base_rate': employee_obj.monthly_ctc if employee_obj.salary_type == 'Monthly' else employee_obj.hourly_rate,
                                'worker_type': worker_type_map.get(employee_obj.job_type, 'FTE')
                            }
                        )

                        for col_name in col_map.keys():
                            if col_name.startswith("[COMP] "):
                                comp_name = col_name.replace("[COMP] ", "").strip()
                                master = SalaryComponentMaster.objects.filter(name=comp_name).first()
                                if master:
                                    val = get_val(row, col_name)
                                    amt = safe_decimal(val)

                                    active_comp = EmployeeSalaryComponent.objects.filter(profile=profile, component=master, effective_to__isnull=True).first()

                                    if active_comp:
                                        if active_comp.monthly_amount != amt:
                                            active_comp.effective_to = now().date() - datetime.timedelta(days=1)
                                            active_comp.save(update_fields=['effective_to'])
                                            if amt > 0: EmployeeSalaryComponent.objects.create(profile=profile, component=master, calculation_type='FIXED', monthly_amount=amt, effective_from=now().date())
                                    else:
                                        if amt > 0: EmployeeSalaryComponent.objects.create(profile=profile, component=master, calculation_type='FIXED', monthly_amount=amt, effective_from=now().date())
                    success_count += 1

                if errors: raise Exception("Validation Failed")
        except Exception as rollback_e:
            if str(rollback_e) != "Validation Failed": errors.append(f"Critical Transaction Error: {str(rollback_e)}")
            
        if errors:
            messages.error(request, f"❌ UPLOAD FAILED: Found {len(errors)} errors. Zero data was saved.")
            for err in errors: messages.warning(request, err)
        else:
            messages.success(request, f"✅ Successfully imported/updated {success_count} employees and synced Smart Components.")

    return redirect('employee_list')


# =====================================================================
# --- MASTER APPRAISAL ENGINE ---
# =====================================================================

@login_required
def appraisal_dashboard(request):
    """The Master UI for searching and executing individual or bulk appraisals."""
    check_module_access(request, 'employees', requires_edit=True)
    if not has_custom_perm(request.user, 'view_financials'):
        raise PermissionDenied("You do not have authorization to execute financial appraisals.")
        
    scoped_qs = get_scoped_queryset(request, Employee.objects.all(), 'employees').filter(status='ACTIVE')
    
    if request.method == 'POST' and 'execute_appraisal' in request.POST:
        emp_id = request.POST.get('employee_id')
        try:
            with transaction.atomic():
                employee = scoped_qs.get(id=emp_id)
                old_ctc = employee.monthly_ctc
                
                hike_perc = safe_decimal(request.POST.get('hike_percentage'))
                is_prorated = request.POST.get('is_prorated') == 'on'
                apply_to_bonus = request.POST.get('apply_to_bonus') == 'on'
                
                new_ctc = safe_decimal(request.POST.get('new_monthly_ctc'))
                new_bonus = safe_decimal(request.POST.get('new_bonus_amount')) if apply_to_bonus else employee.bonus_amount
                eff_date = request.POST.get('effective_date')
                
                if not eff_date:
                    messages.error(request, "Effective Date is mandatory.")
                    return redirect('appraisal_dashboard')

                eff_date_obj = datetime.datetime.strptime(eff_date, '%Y-%m-%d').date()

                appraisal = AppraisalHistory.objects.create(
                    employee=employee,
                    appraisal_date=eff_date_obj,
                    previous_salary_type=employee.salary_type,
                    previous_monthly_ctc=old_ctc,
                    previous_hourly_rate=employee.hourly_rate,
                    hike_percentage=hike_perc,
                    is_prorated=is_prorated,
                    new_salary_type='Monthly',
                    new_monthly_ctc=new_ctc,
                    new_hourly_rate=employee.hourly_rate,
                    new_bonus_type=employee.bonus_type,
                    new_bonus_amount=new_bonus,
                    comments=request.POST.get('comments', 'Individual Smart Appraisal'),
                    executed_by=request.user
                )
                
                LogEntry.objects.create(
                    user_id=request.user.id, content_type_id=ContentType.objects.get_for_model(Employee).pk,
                    object_id=employee.id, object_repr=str(employee)[:200], action_flag=CHANGE,
                    change_message=f"Appraisal Executed: {old_ctc} -> {new_ctc} ({hike_perc}% Hike). Prorated: {is_prorated}."
                )
                
                messages.success(request, f"Appraisal successfully executed for {employee.first_name}. Smart Components have auto-adjusted.")
        except Exception as e:
            messages.error(request, f"Appraisal failed: {str(e)}")
            
        return redirect('appraisal_dashboard')

    recent_appraisals = AppraisalHistory.objects.filter(employee__in=scoped_qs).select_related('employee').order_by('-appraisal_date')[:50]
    
    return render(request, 'employees/appraisal_dashboard.html', {
        'employees': scoped_qs.order_by('first_name'),
        'recent_appraisals': recent_appraisals,
        'job_type_choices': Employee.JOB_TYPE_CHOICES
    })

@login_required
def get_employee_appraisal_data(request, id):
    """AJAX endpoint that feeds the frontend Math engine & History Table."""
    if not has_custom_perm(request.user, 'view_financials'):
        return JsonResponse({'error': 'Unauthorized'}, status=403)
        
    employee = get_object_or_404(Employee, id=id)
    appraisals = employee.appraisals.order_by('-appraisal_date')
    last_appraisal = appraisals.first()
    
    baseline_date = last_appraisal.appraisal_date if last_appraisal else employee.joining_date
    if not baseline_date: baseline_date = now().date()
    
    today = now().date()
    rd = relativedelta(today, baseline_date)
    months_passed = rd.years * 12 + rd.months + (1 if rd.days > 15 else 0)
    
    # 🛡️ ARCHITECTURE FIX: Serialize the employee's history for the frontend table
    history_data = []
    for app in appraisals:
        history_data.append({
            'date': app.appraisal_date.strftime('%Y-%m-%d'),
            'old_ctc': float(app.previous_monthly_ctc),
            'new_ctc': float(app.new_monthly_ctc),
            'hike': float(app.hike_percentage),
            'comments': app.comments
        })
    
    return JsonResponse({
        'name': f"{employee.first_name} {employee.last_name}",
        'joining_date': employee.joining_date.strftime('%Y-%m-%d') if employee.joining_date else None,
        'last_appraisal_date': last_appraisal.appraisal_date.strftime('%Y-%m-%d') if last_appraisal else 'Never',
        'months_passed': months_passed,
        'current_monthly_ctc': float(employee.monthly_ctc),
        'current_bonus': float(employee.bonus_amount),
        'currency': employee.currency,
        'history': history_data
    })

@login_required
def bulk_appraisal_export(request):
    """Upgraded Bulk Engine with Eligibility Filter and Prorated Columns."""
    if not has_custom_perm(request.user, 'use_bulk_tools'):
        raise PermissionDenied("You do not have permission to use bulk tools.")
        
    eligibility_date_str = request.GET.get('eligibility_date')
    job_type = request.GET.get('job_type')
    
    qs = get_scoped_queryset(request, Employee.objects.all(), 'employees').filter(status='ACTIVE', salary_type='Monthly')
    
    if job_type: qs = qs.filter(job_type=job_type)
    if eligibility_date_str:
        eligibility_date = datetime.datetime.strptime(eligibility_date_str, '%Y-%m-%d').date()
        qs = qs.filter(joining_date__lt=eligibility_date) # Only those hired BEFORE the cutoff
        
    wb = Workbook()
    ws = wb.active
    ws.title = "Appraisals"
    
    headers = [
        '*Employee ID', 'First Name', 'Last Name', 'Department', 'Designation', 
        'Joining Date', 'Current Monthly CTC', 'Current Bonus', 
        '*Target Hike %', '*Is Prorated (TRUE/FALSE)', '*Apply to Bonus (TRUE/FALSE)',
        '*Effective Date (YYYY-MM-DD)', 'Comments'
    ]
    highlight_excel_headers(ws, headers)
    
    for emp in qs.select_related('department'):
        ws.append([
            emp.employee_id, emp.first_name, emp.last_name, 
            emp.department.name if emp.department else "", emp.designation,
            str(emp.joining_date) if emp.joining_date else "",
            float(emp.monthly_ctc), float(emp.bonus_amount),
            0.0, 'FALSE', 'FALSE', now().date().strftime('%Y-%m-%d'), ''
        ])
        
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Bulk_Appraisal_Template.xlsx"'
    wb.save(response)
    return response

@login_required
def bulk_appraisal_import(request):
    """Processes the exported sheet with Math execution."""
    if not has_custom_perm(request.user, 'use_bulk_tools'): raise PermissionDenied()

    if request.method == 'POST' and request.FILES.get('excel_file'):
        wb = load_workbook(request.FILES['excel_file'], data_only=True)
        ws = wb.active
        
        errors = []
        success_count = 0
        
        try:
            with transaction.atomic():
                for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                    emp_id = row[0]
                    if not emp_id: continue
                    
                    try:
                        emp = Employee.objects.get(employee_id=str(emp_id).strip())
                    except Employee.DoesNotExist:
                        errors.append(f"Row {row_idx}: Employee ID '{emp_id}' not found.")
                        continue
                        
                    hike_perc = safe_decimal(row[8])
                    is_prorated = str(row[9]).strip().upper() == 'TRUE'
                    apply_to_bonus = str(row[10]).strip().upper() == 'TRUE'
                    
                    try: eff_date = clean_excel_date_strict(row[11], "Effective Date", row_idx)
                    except ValueError as e: 
                        errors.append(str(e))
                        continue
                        
                    if hike_perc <= 0: continue # Skip empty rows safely
                    
                    # Mathematical Execution
                    base_hike = hike_perc
                    if is_prorated:
                        last_appraisal = emp.appraisals.order_by('-appraisal_date').first()
                        baseline_date = last_appraisal.appraisal_date if last_appraisal else emp.joining_date
                        if not baseline_date: baseline_date = now().date()
                        
                        rd = relativedelta(eff_date, baseline_date)
                        months_passed = rd.years * 12 + rd.months
                        if months_passed < 12:
                            base_hike = (hike_perc / Decimal('12.00')) * Decimal(str(months_passed))
                            
                    new_ctc = emp.monthly_ctc * (Decimal('1.00') + (base_hike / Decimal('100.00')))
                    new_bonus = emp.bonus_amount * (Decimal('1.00') + (base_hike / Decimal('100.00'))) if apply_to_bonus else emp.bonus_amount

                    AppraisalHistory.objects.create(
                        employee=emp, appraisal_date=eff_date,
                        previous_salary_type=emp.salary_type, previous_monthly_ctc=emp.monthly_ctc,
                        previous_hourly_rate=emp.hourly_rate, hike_percentage=base_hike, is_prorated=is_prorated,
                        new_salary_type='Monthly', new_monthly_ctc=new_ctc.quantize(Decimal('0.00')), 
                        new_hourly_rate=emp.hourly_rate,
                        new_bonus_type=emp.bonus_type, new_bonus_amount=new_bonus.quantize(Decimal('0.00')), 
                        comments=str(row[12]).strip() if row[12] else 'Bulk Mass Appraisal',
                        executed_by=request.user
                    )
                    success_count += 1

                if errors: raise Exception("Validation Failed")
        except Exception as e:
            if str(e) != "Validation Failed": errors.append(f"Transaction Error: {str(e)}")
            
        if errors:
            messages.error(request, f"❌ MASS APPRAISAL FAILED: Found {len(errors)} errors. Zero data was saved.")
            for err in errors: messages.warning(request, err)
        else:
            messages.success(request, f"✅ Successfully processed {success_count} mathematical appraisals.")
            
    return redirect('appraisal_dashboard')