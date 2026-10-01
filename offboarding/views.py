# C:\Users\dharminder.singh\Documents\AgencyOS\offboarding\views.py

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.timezone import now
from django.db import transaction
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied

# Audit Logging
from django.contrib.admin.models import LogEntry, ADDITION, CHANGE
from django.contrib.contenttypes.models import ContentType

from .models import Resignation, ExitTask
from .forms import ResignationForm, ApprovalForm
from employees.models import Employee
from attendance.utils import get_manageable_employees

# --- 🛡️ SECURITY HELPER: MATRIX RBAC ---
def get_offboarding_access_level(user):
    if user.is_superuser:
        return 'full'
    try:
        from management.models import UserModulePermission
        perm = UserModulePermission.objects.get(user=user, module_name='offboarding')
        return perm.access_level
    except Exception:
        return 'none'

@login_required
def resignation_list(request):
    access_level = get_offboarding_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view the Offboarding module.")

    # 🛡️ SECURITY: Row-Level Security (RLS)
    if access_level in ['edit', 'full']:
        resignations = Resignation.objects.all().order_by('-notice_period_start')
    else:
        manageable = get_manageable_employees(request.user)
        resignations = Resignation.objects.filter(employee__in=manageable).order_by('-notice_period_start')
        
    status_filter = request.GET.get('status', '')
    if status_filter:
        resignations = resignations.filter(status=status_filter)
        
    paginator = Paginator(resignations, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'offboarding/list.html', {
        'page_obj': page_obj,
        'current_status': status_filter,
        'can_edit': access_level in ['edit', 'full']
    })

@login_required
def resignation_create(request):
    access_level = get_offboarding_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("Unauthorized.")

    # 🛡️ Limit dropdown scope to hierarchy unless they are global HR
    manageable_qs = None if access_level in ['edit', 'full'] else get_manageable_employees(request.user)

    if request.method == 'POST':
        form = ResignationForm(request.POST, manageable_employees=manageable_qs)
        if form.is_valid():
            with transaction.atomic():
                resignation = form.save()
                
                # 1. Sync Employee Master Status
                employee = resignation.employee
                employee.status = 'NOTICE'
                employee.save(update_fields=['status'])
                
                # 2. Automate Standard Exit Tasks Generation
                default_tasks = [
                    {'name': 'Conduct Exit Interview', 'owner': 'HR'},
                    {'name': 'Revoke Email & System Access', 'owner': 'IT'},
                    {'name': 'Collect Company Laptop/Assets', 'owner': 'IT'},
                    {'name': 'Process Full & Final Settlement', 'owner': 'Finance'},
                    {'name': 'Handover Project Documents', 'owner': 'Manager'},
                ]
                for task in default_tasks:
                    ExitTask.objects.create(
                        resignation=resignation,
                        task_name=task['name'],
                        department_owner=task['owner']
                    )
                
                # 3. Audit Log
                LogEntry.objects.create(
                    user_id=request.user.id, content_type_id=ContentType.objects.get_for_model(Resignation).pk,
                    object_id=resignation.id, object_repr=str(resignation), action_flag=ADDITION,
                    change_message="Initiated Offboarding & generated standard exit tasks."
                )

                messages.success(request, f"Offboarding initiated for {employee.first_name}. Tasks generated.")
                return redirect('offboarding_detail', id=resignation.id)
    else:
        form = ResignationForm(manageable_employees=manageable_qs)

    return render(request, 'offboarding/form.html', {'form': form, 'title': 'Initiate Offboarding'})

@login_required
def resignation_detail(request, id):
    access_level = get_offboarding_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("Unauthorized.")

    resignation = get_object_or_404(Resignation, id=id)
    
    # 🛡️ SECURITY: Prevent IDOR on specific offboarding records
    if access_level not in ['edit', 'full']:
        manageable = get_manageable_employees(request.user)
        if resignation.employee not in manageable:
            raise PermissionDenied("You are not authorized to view this employee's offboarding record.")

    can_edit = access_level in ['edit', 'full']
    tasks = resignation.tasks.all()
    
    # ARCHITECTURE FIX 1: Self-Healing for records made in Django Admin
    if tasks.count() == 0 and resignation.status != 'RETRACTED':
        default_tasks = [
            {'name': 'Conduct Exit Interview', 'owner': 'HR'},
            {'name': 'Revoke Email & System Access', 'owner': 'IT'},
            {'name': 'Collect Company Laptop/Assets', 'owner': 'IT'},
            {'name': 'Process Full & Final Settlement', 'owner': 'Finance'},
            {'name': 'Handover Project Documents', 'owner': 'Manager'},
        ]
        for task in default_tasks:
            ExitTask.objects.create(resignation=resignation, task_name=task['name'], department_owner=task['owner'])
        tasks = resignation.tasks.all()

    total_tasks = tasks.count()
    completed_tasks = tasks.filter(is_completed=True).count()
    progress_percent = int((completed_tasks / total_tasks * 100)) if total_tasks > 0 else 0

    if request.method == 'POST':
        if not can_edit:
            raise PermissionDenied("You require Edit permissions to modify offboarding status.")

        # ARCHITECTURE FIX 2: The Finalize Action (Soft Delete Execution)
        if 'finalize_offboarding' in request.POST:
            with transaction.atomic():
                resignation.status = 'COMPLETED'
                resignation.save(update_fields=['status'])
                
                emp = resignation.employee
                emp.status = 'EXIT'
                emp.exit_date = resignation.approved_last_day or resignation.requested_last_day
                emp.save(update_fields=['status', 'exit_date'])
                
                LogEntry.objects.create(
                    user_id=request.user.id, content_type_id=ContentType.objects.get_for_model(Employee).pk,
                    object_id=emp.id, object_repr=str(emp)[:200], action_flag=CHANGE,
                    change_message=f"Offboarding Finalized. Marked as EXIT. Last day: {emp.exit_date}"
                )
                
                messages.success(request, f"Success: {emp.first_name} has been officially marked as EXITED.")
                return redirect('offboarding_detail', id=id)

        # Standard Status Update Form
        else:
            form = ApprovalForm(request.POST, instance=resignation)
            if form.is_valid():
                with transaction.atomic():
                    updated_resignation = form.save()
                    
                    if updated_resignation.status == 'RETRACTED':
                        updated_resignation.employee.status = 'ACTIVE'
                        updated_resignation.employee.exit_date = None
                        updated_resignation.employee.save(update_fields=['status', 'exit_date'])
                    
                    messages.success(request, "Resignation status updated successfully.")
                    return redirect('offboarding_detail', id=id)
    else:
        form = ApprovalForm(instance=resignation)

    return render(request, 'offboarding/detail.html', {
        'resignation': resignation,
        'tasks': tasks,
        'form': form,
        'progress': progress_percent,
        'can_edit': can_edit
    })

@login_required
def toggle_exit_task(request, task_id):
    if request.method == 'POST':
        access_level = get_offboarding_access_level(request.user)
        if access_level not in ['edit', 'full']:
            raise PermissionDenied("You require Edit permissions to complete exit tasks.")
            
        task = get_object_or_404(ExitTask, id=task_id)
        task.is_completed = not task.is_completed
        task.completed_on = now() if task.is_completed else None
        task.save()
        messages.success(request, f"Task '{task.task_name}' updated.")
        return redirect('offboarding_detail', id=task.resignation.id)
    return redirect('offboarding_list')