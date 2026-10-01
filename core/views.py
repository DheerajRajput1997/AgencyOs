# C:\Users\dharminder.singh\Documents\AgencyOS\core\views.py

import csv
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseRedirect
from django.apps import apps
from django.contrib.auth.models import User
from django.contrib import messages
from django.db import connection, transaction
from django.core.exceptions import PermissionDenied

try:
    from management.models import UserModulePermission
except ImportError:
    UserModulePermission = None

# =====================================================================
# 1. CENTRAL AGENCY DASHBOARD (The Home Page)
# =====================================================================
@login_required
def home(request):
    if connection.schema_name == 'public':
        is_platform_admin = request.user.is_superuser or request.user.is_staff
        return HttpResponse(
            f"""
            <div style="font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; text-align: center; padding: 100px; background-color: #072942; color: white; min-height: 100vh;">
                <h1 style="font-size: 3rem; margin-bottom: 10px;">🚀 AgencyOS <span style="color: #2DBFF9;">Master SaaS</span></h1>
                <p style="font-size: 1.2rem; opacity: 0.8; max-width: 600px; margin: 0 auto 30px;">
                    This is the <strong>Public Management Domain</strong>. You are currently logged in as a Platform Administrator.
                </p>
                <div style="background: rgba(255,255,255,0.05); padding: 30px; border-radius: 12px; display: inline-block; border: 1px solid rgba(255,255,255,0.1);">
                    <h3 style="margin-top: 0;">Platform Actions</h3>
                    <a href="/admin/core/client/" style="display: block; background: #2DBFF9; color: #072942; padding: 12px 25px; text-decoration: none; border-radius: 6px; font-weight: bold; margin-bottom: 10px;">Manage Agencies (Clients)</a>
                    <a href="/admin/core/domain/" style="display: block; background: white; color: #072942; padding: 12px 25px; text-decoration: none; border-radius: 6px; font-weight: bold; margin-bottom: 10px;">Manage Domains (URLs)</a>
                    <hr style="border: 0; border-top: 1px solid rgba(255,255,255,0.1); margin: 20px 0;">
                    <a href="/admin/" style="color: #2DBFF9; text-decoration: none;">Open Full Django Admin</a>
                </div>
                <p style="margin-top: 40px; font-size: 0.9rem; opacity: 0.6;">
                    To see an actual Agency Dashboard, please log in via an agency subdomain.
                </p>
            </div>
            """
        )

    from employees.models import Employee, Department
    from attendance.models import LeaveRequest
    
    has_clients = apps.is_installed('clients')
    has_onboarding = apps.is_installed('management')

    try:
        employee = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        employee = None

    context = {
        'employee': employee,
        'total_employees': Employee.objects.filter(status='ACTIVE').count(),
        'departments_count': Department.objects.count(),
        'new_hires': Employee.objects.order_by('-joining_date')[:5],
    }

    if has_onboarding:
        from management.models import OnboardingRequest
        context['onboarding_count'] = OnboardingRequest.objects.exclude(
            current_stage__in=['Rejected', 'Onboarded', 'Completed']
        ).count()

    if has_clients:
        from clients.models import Project
        context['active_projects'] = Project.objects.exclude(status='Archived').count()

    if employee:
        subordinates = Employee.objects.filter(manager=employee)
        if subordinates.exists():
            context['is_manager'] = True
            context['pending_leaves'] = LeaveRequest.objects.filter(employee__in=subordinates, status='PENDING').count()

    if request.user.is_superuser or request.user.is_staff:
        context['is_admin'] = True
        context['on_bench'] = Employee.objects.filter(status='BENCH').count()
        context['on_notice'] = Employee.objects.filter(status='NOTICE').count()

    return render(request, 'home.html', context)

# =====================================================================
# 2. UNIVERSAL EXPORT ENGINE
# =====================================================================
@login_required
def export_report(request):
    # 🛡️ SECURITY: Exporting massive system reports should be locked to admin/leadership
    if not (request.user.is_staff or request.user.is_superuser):
        raise PermissionDenied("Unauthorized. Only management can execute system-wide exports.")

    if request.method == 'POST':
        report_type = request.POST.get('report_type')
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        status = request.POST.get('status')

        config = {
            'clients': {'app': 'clients', 'model': 'Client', 'date_field': 'created_at'},
            'projects': {'app': 'clients', 'model': 'Project', 'date_field': 'start_date'},
            'employees': {'app': 'employees', 'model': 'Employee', 'date_field': 'joining_date'},
            'onboarding': {'app': 'management', 'model': 'OnboardingRequest', 'date_field': 'created_at'},
            'expenses': {'app': 'finance', 'model': 'ExpenseClaim', 'date_field': 'created_at'},
        }

        if report_type not in config:
            return HttpResponse("Invalid Report Type", status=400)

        target_config = config[report_type]
        try:
            Model = apps.get_model(target_config['app'], target_config['model'])
        except LookupError:
             return HttpResponse(f"Model {target_config['model']} not found", status=404)

        queryset = Model.objects.all()

        if start_date and end_date:
            date_field = target_config['date_field']
            filter_kwargs = {f"{date_field}__range": [start_date, end_date]}
            queryset = queryset.filter(**filter_kwargs)

        if status and status != 'ALL':
            if hasattr(Model, 'status'):
                 queryset = queryset.filter(status=status)
            elif hasattr(Model, 'current_stage'):
                 queryset = queryset.filter(current_stage=status)

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{report_type}_report.csv"'

        writer = csv.writer(response)
        field_names = [field.name for field in Model._meta.fields]
        writer.writerow(field_names)

        for obj in queryset:
            writer.writerow([getattr(obj, field) for field in field_names])

        return response
    
    # Stateful Redirection: Never redirect to home on failed action, return to referer.
    return HttpResponseRedirect(request.META.get('HTTP_REFERER', '/'))

# =====================================================================
# 3. DYNAMIC RBAC MATRIX & PERMISSION MANAGER
# =====================================================================
@login_required
def manage_permissions(request):
    """
    Tenant-specific UI for managing user logins and module access.
    """
    if connection.schema_name == 'public':
        return HttpResponse("<h1>🛑 SECURITY BLOCK</h1><p>Access via tenant subdomain only.</p>", status=403)

    if not (request.user.is_staff or request.user.is_superuser):
        raise PermissionDenied("You do not have authorization to manage system permissions.")

    from employees.models import Employee 

    if request.method == 'POST' and 'create_new_user' in request.POST:
        new_username = request.POST.get('new_username').strip()
        new_email = request.POST.get('new_email').strip()
        new_password = request.POST.get('new_password')
        link_emp_id = request.POST.get('link_emp_id')

        if User.objects.filter(username=new_username).exists():
            messages.error(request, f"Error: A user with username '{new_username}' already exists.")
            return HttpResponseRedirect(request.META.get('HTTP_REFERER', request.path))
            
        with transaction.atomic():
            new_user = User.objects.create_user(username=new_username, email=new_email, password=new_password)
            if link_emp_id:
                # 🛡️ SECURITY: Implicit isolation. `.get_object_or_404()` uses current tenant schema.
                emp = get_object_or_404(Employee, id=link_emp_id)
                emp.user = new_user
                emp.save()
        messages.success(request, f"Successfully created login for {new_username}.")
        return redirect(f"{request.path}?user_id={new_user.id}")

    users = User.objects.all().order_by('username')
    selected_user_id = request.GET.get('user_id') or request.POST.get('user_id')
    selected_user = None
    linked_employee = None
    
    # Central definitions including the newly requested sub-modules
    MODULE_CATEGORIES = [
        {
            'category_name': 'HR Hub',
            'modules': [
                {
                    'name': 'Onboarding Pipeline', 'field_name': 'management',
                    'sub_modules': [
                        {'name': '↳ Initiate Request (TA/HR)', 'field_name': 'onboarding_initiate'},
                        {'name': '↳ L1 Manager Approval', 'field_name': 'onboarding_l1'},
                        {'name': '↳ L2 Super Manager Approval', 'field_name': 'onboarding_l2'},
                        {'name': '↳ Document Verification', 'field_name': 'onboarding_docs'},
                        {'name': '↳ IT Asset Provisioning', 'field_name': 'onboarding_it'},
                    ]
                },
                {
                    'name': 'Employee Master', 'field_name': 'employees',
                    'sub_modules': [
                        {'name': '↳ View Employee Data', 'field_name': 'employees_view'},
                        {'name': '↳ Financials & CTC (Sensitive Info)', 'field_name': 'view_financials'},
                        {'name': '↳ Bulk Tools & Mass Appraisals', 'field_name': 'use_bulk_tools'},
                        {'name': '↳ Component Engine Configuration', 'field_name': 'employees_compensation'},
                    ]
                },
                {
                    'name': 'Attendance & Leaves', 'field_name': 'attendance',
                    'sub_modules': [
                        {'name': '↳ Approve Leave Requests', 'field_name': 'attendance_leave_approve'},
                        {'name': '↳ Approve Timesheets', 'field_name': 'attendance_timesheet_approve'},
                        {'name': '↳ Clock In / Out Access', 'field_name': 'attendance_clock_in'},
                        {'name': '↳ Fill Timesheet', 'field_name': 'attendance_fill_timesheet'},
                    ]
                },
                {'name': 'Offboarding', 'field_name': 'offboarding', 'sub_modules': []},
            ]
        },
        {
            'category_name': 'Agency Hub',
            'modules': [
                {
                    'name': 'Clients & Projects', 'field_name': 'clients',
                    'sub_modules': [
                        {'name': '↳ Assign Project Allocations', 'field_name': 'clients_allocation'},
                    ]
                },
                {'name': 'Contracts Hub', 'field_name': 'contracts', 'sub_modules': []},
                {'name': 'Billing / Invoicing', 'field_name': 'billing', 'sub_modules': []},
                {'name': 'Payroll Processing', 'field_name': 'payroll', 'sub_modules': []},
                {
                    'name': 'Expenses', 'field_name': 'finance',
                    'sub_modules': [
                        {'name': '↳ Expense Approvals', 'field_name': 'finance_approvals'},
                    ]
                },
                {'name': 'Hardware Inventory', 'field_name': 'inventory', 'sub_modules': []},
            ]
        }
    ]

    # FIX: Unconditionally initialize default levels so the frontend template NEVER crashes.
    for category in MODULE_CATEGORIES:
        for mod in category['modules']:
            mod['level'] = 'none'
            for sub in mod.get('sub_modules', []):
                sub['level'] = 'none'

    if selected_user_id:
        selected_user = get_object_or_404(User, id=selected_user_id)
        linked_employee = Employee.objects.filter(user=selected_user).first()
        
        if request.method == 'POST' and 'save_permissions' in request.POST:
            with transaction.atomic():
                
                if 'clone_permissions' in request.POST:
                    clone_from_id = request.POST.get('clone_from_user_id')
                    if clone_from_id:
                        source_user = get_object_or_404(User, id=clone_from_id)
                        if UserModulePermission:
                            UserModulePermission.objects.filter(user=selected_user).delete()
                            source_perms = UserModulePermission.objects.filter(user=source_user)
                            perms_to_create = [
                                UserModulePermission(user=selected_user, module_name=sp.module_name, access_level=sp.access_level)
                                for sp in source_perms
                            ]
                            UserModulePermission.objects.bulk_create(perms_to_create)
                        selected_user.is_staff = source_user.is_staff
                        selected_user.save(update_fields=['is_staff'])
                        messages.success(request, f"Successfully cloned permissions from {source_user.username}.")
                        return redirect(f"{request.path}?user_id={selected_user.id}")

                emp_id = request.POST.get('employee_id')
                Employee.objects.filter(user=selected_user).update(user=None)
                if emp_id:
                    # 🛡️ SECURITY: Prevent cross-tenant ID injection when binding users
                    emp = get_object_or_404(Employee, id=emp_id) 
                    emp.user = selected_user
                    emp.save()
                
                selected_user.is_staff = request.POST.get('is_global_admin') == 'on'
                selected_user.save(update_fields=['is_staff'])

                if UserModulePermission:
                    for category in MODULE_CATEGORIES:
                        for mod in category['modules']:
                            level = request.POST.get(mod['field_name'], 'none')
                            UserModulePermission.objects.update_or_create(
                                user=selected_user, module_name=mod['field_name'], defaults={'access_level': level}
                            )
                            for sub in mod.get('sub_modules', []):
                                sub_level = request.POST.get(sub['field_name'], 'none')
                                UserModulePermission.objects.update_or_create(
                                    user=selected_user, module_name=sub['field_name'], defaults={'access_level': sub_level}
                                )
                else:
                    messages.warning(request, "System Error: UserModulePermission framework missing. Changes were not saved.")
                
            messages.success(request, f"Access control updated securely for {selected_user.username}")
            return redirect(f"{request.path}?user_id={selected_user.id}")

        # FIX: Populate existing database permissions safely over the guaranteed default structure
        if UserModulePermission:
            user_perms = {p.module_name: p.access_level for p in UserModulePermission.objects.filter(user=selected_user)}
            for category in MODULE_CATEGORIES:
                for mod in category['modules']:
                    if mod['field_name'] in user_perms:
                        mod['level'] = user_perms[mod['field_name']]
                    for sub in mod.get('sub_modules', []):
                        if sub['field_name'] in user_perms:
                            sub['level'] = user_perms[sub['field_name']]

    unlinked_employees = Employee.objects.filter(user__isnull=True)
    if linked_employee:
        unlinked_employees = (unlinked_employees | Employee.objects.filter(id=linked_employee.id)).distinct()

    context = {
        'users': users,
        'selected_user': selected_user,
        'linked_employee': linked_employee,
        'unlinked_employees': unlinked_employees.order_by('first_name'),
        'ui_modules': MODULE_CATEGORIES,
        'is_global_admin': selected_user.is_staff if selected_user else False,
    }
    return render(request, 'manage_permissions.html', context)