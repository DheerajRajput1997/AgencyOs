# C:\Users\dharminder.singh\Documents\AgencyOS\tasks\views.py

import json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Q
from django.contrib.contenttypes.models import ContentType
from .models import Task, TaskLinkedItem, TaskActivityLog, TaskComment, TATStatus, TaskStatus
from employees.models import Employee

def _check_task_access(employee, task):
    """🔒 HELPER: Enforces strict RBAC for Task access."""
    if task.assigned_by != employee and employee not in task.assignees.all():
        raise PermissionDenied("Unauthorized Access. You are neither the assigner nor an assignee on this task.")

@login_required
def task_dashboard(request):
    """The main Kanban board for viewing and managing assigned tasks."""
    employee = request.user.employee
    
    # Optimized dashboard query
    my_tasks = Task.objects.filter(assignees=employee).prefetch_related('assignees', 'linked_items').order_by('-created_at')
    delegated_tasks = Task.objects.filter(assigned_by=employee).prefetch_related('assignees', 'linked_items').order_by('-created_at')

    context = {
        'todo_tasks': my_tasks.filter(status='TODO'),
        'in_progress_tasks': my_tasks.filter(status='IN_PROGRESS'),
        'review_tasks': my_tasks.filter(status='IN_REVIEW'),
        'completed_tasks': my_tasks.filter(status='COMPLETED'),
        'delegated_tasks': delegated_tasks,
    }
    return render(request, 'tasks/dashboard.html', context)

@login_required
def search_employees(request):
    """AJAX API for the Gmail-style assignee chip input."""
    query = request.GET.get('q', '').strip()
    if len(query) < 2:
        return JsonResponse({'results': []})
        
    employees = Employee.objects.filter(
        Q(first_name__icontains=query) | 
        Q(last_name__icontains=query) | 
        Q(email__icontains=query)
    )[:10] 
    
    data = [{'id': e.id, 'name': f"{e.first_name} {e.last_name}", 'email': e.email} for e in employees]
    return JsonResponse({'results': data})

@login_required
def create_global_task(request):
    """Handles the creation of the task from the Global Modal."""
    if request.method == 'POST':
        title = request.POST.get('title')
        assignee_ids_raw = request.POST.get('assignee_ids', '')
        priority = request.POST.get('priority', 'MEDIUM')
        description = request.POST.get('description', '')
        source_url = request.POST.get('source_url', '')
        
        tat_enabled = request.POST.get('tat_enabled') == 'on'
        tat_deadline = request.POST.get('tat_deadline') if tat_enabled else None
        linked_items_raw = request.POST.get('linked_items', '[]')

        assignee_ids = [aid.strip() for aid in assignee_ids_raw.split(',') if aid.strip().isdigit()]
        valid_employees = Employee.objects.filter(id__in=assignee_ids)

        if not valid_employees.exists():
            messages.error(request, "Task Failed: No valid assignees selected.")
            return redirect(request.META.get('HTTP_REFERER', 'task_dashboard'))
        
        task = Task.objects.create(
            title=title,
            description=description,
            assigned_by=request.user.employee,
            priority=priority,
            source_url=source_url,
            tat_enabled=tat_enabled,
            tat_deadline=tat_deadline,
            tat_status=TATStatus.SET if tat_enabled else TATStatus.SET
        )

        task.assignees.add(*valid_employees)

        try:
            linked_items = json.loads(linked_items_raw)
            for item in linked_items:
                try:
                    ct = ContentType.objects.get(app_label=item['app'], model=item['model'])
                    TaskLinkedItem.objects.create(task=task, content_type=ct, object_id=item['id'])
                except ContentType.DoesNotExist:
                    continue 
        except json.JSONDecodeError:
            pass 

        TaskActivityLog.objects.create(
            task=task, actor=request.user.employee,
            action_type='CREATED', description=f"Task dispatched to {valid_employees.count()} employee(s)."
        )

        messages.success(request, f"Task '{title}' dispatched securely!")
        return redirect(request.META.get('HTTP_REFERER', 'task_dashboard'))
        
    return redirect('task_dashboard')

@login_required
def task_detail(request, task_id):
    """🚀 ENHANCED: Loads task, enforces RBAC, and handles status updates."""
    task = get_object_or_404(Task, id=task_id)
    employee = request.user.employee
    
    # 🔒 RBAC ENFORCEMENT
    _check_task_access(employee, task)
    
    if request.method == 'POST':
        new_status = request.POST.get('status')
        if new_status in dict(TaskStatus.choices):
            old_status = task.get_status_display()
            task.status = new_status
            task.save()
            
            TaskActivityLog.objects.create(
                task=task, actor=employee,
                action_type='STATUS_CHANGED', 
                description=f"Status changed from {old_status} to {task.get_status_display()}."
            )
            messages.success(request, "Task status updated!")
            return redirect('task_detail', task_id=task.id)

    context = {
        'task': task,
        'activity_logs': task.activity_logs.all(),
        'comments': task.comments.all(),
        'status_choices': TaskStatus.choices,
        'is_assigner': task.assigned_by == employee
    }
    return render(request, 'tasks/detail.html', context)

@login_required
def add_task_comment(request, task_id):
    """💬 COMMUNICATION: Handles inline thread comments."""
    if request.method != 'POST':
        return redirect('task_dashboard')
        
    task = get_object_or_404(Task, id=task_id)
    employee = request.user.employee
    _check_task_access(employee, task)
    
    content = request.POST.get('content', '').strip()
    is_manager_review = request.POST.get('is_manager_review') == 'on'
    
    # Only the assigner can mark a comment as a "Manager Review"
    if is_manager_review and task.assigned_by != employee:
        is_manager_review = False 

    if content:
        TaskComment.objects.create(
            task=task,
            author=employee,
            content=content,
            is_manager_review=is_manager_review
        )
        # Automatically adjust status if the manager is requesting a revision
        if is_manager_review:
            task.status = TaskStatus.REVISION_REQUESTED
            task.save()
            TaskActivityLog.objects.create(
                task=task, actor=employee, action_type='REVISION_REQUESTED', 
                description="Manager requested a revision."
            )

        messages.success(request, "Comment posted.")
    
    return redirect('task_detail', task_id=task.id)

@login_required
def challenge_tat(request, task_id):
    """⏱️ TAT ENGINE: Assignees can challenge the target time."""
    if request.method != 'POST':
        return redirect('task_dashboard')
        
    task = get_object_or_404(Task, id=task_id)
    employee = request.user.employee
    _check_task_access(employee, task)
    
    new_time = request.POST.get('tat_proposed')
    reason = request.POST.get('tat_reason', '').strip()
    
    if new_time and reason and task.tat_enabled:
        task.tat_proposed = new_time
        task.tat_reason = reason
        task.tat_status = TATStatus.CHALLENGED
        task.save()
        
        TaskActivityLog.objects.create(
            task=task, actor=employee, action_type='TAT_CHALLENGED', 
            description=f"Challenged deadline. Proposed: {new_time}. Reason: {reason}"
        )
        messages.warning(request, "Turnaround time challenged. Awaiting manager approval.")
        
    return redirect('task_detail', task_id=task.id)