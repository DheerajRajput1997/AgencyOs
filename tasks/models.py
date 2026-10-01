# C:\Users\dharminder.singh\Documents\AgencyOS\tasks\models.py

from django.db import models
from django.contrib.contenttypes.models import ContentType
from django.contrib.contenttypes.fields import GenericForeignKey
from employees.models import Employee
from clients.models import Project
from communications.models import PinnedEmailThread

class TaskPriority(models.TextChoices):
    LOW = 'LOW', 'Low'
    MEDIUM = 'MEDIUM', 'Medium'
    HIGH = 'HIGH', 'High'
    URGENT = 'URGENT', 'Urgent'

class TaskStatus(models.TextChoices):
    TODO = 'TODO', 'To Do'
    IN_PROGRESS = 'IN_PROGRESS', 'In Progress'
    IN_REVIEW = 'IN_REVIEW', 'Manager Review'
    REVISION_REQUESTED = 'REVISION', 'Revision Requested'
    COMPLETED = 'COMPLETED', 'Completed'

class TATStatus(models.TextChoices):
    SET = 'SET', 'Target Set'
    CHALLENGED = 'CHALLENGED', 'Assignee Challenged Time'
    ACCEPTED = 'ACCEPTED', 'Manager Accepted New Time'
    REJECTED = 'REJECTED', 'Manager Rejected New Time'

class Task(models.Model):
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)
    
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='tasks', blank=True, null=True)
    
    # 🚀 MULTI-ASSIGNEE & DELEGATION
    assigned_by = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='tasks_delegated')
    assignees = models.ManyToManyField(Employee, related_name='tasks_received')
    can_reassign = models.BooleanField(default=True, help_text="Can the assignee delegate this further?")
    
    # Context Linking (Emails, URLs)
    source_url = models.URLField(max_length=1000, blank=True, null=True)
    source_email = models.ForeignKey(PinnedEmailThread, on_delete=models.SET_NULL, null=True, blank=True, related_name='generated_tasks')
    
    # Status & Priority
    priority = models.CharField(max_length=20, choices=TaskPriority.choices, default=TaskPriority.MEDIUM)
    status = models.CharField(max_length=20, choices=TaskStatus.choices, default=TaskStatus.TODO)
    
    # 🚀 TAT (TURN AROUND TIME) NEGOTIATION ENGINE
    tat_enabled = models.BooleanField(default=False)
    tat_deadline = models.DateTimeField(null=True, blank=True, help_text="Original target time set by assigner")
    tat_proposed = models.DateTimeField(null=True, blank=True, help_text="New time proposed by assignee")
    tat_reason = models.TextField(blank=True, null=True, help_text="Reason for challenging the TAT")
    tat_status = models.CharField(max_length=20, choices=TATStatus.choices, default=TATStatus.SET)
    
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'tasks'

    def __str__(self):
        return self.title


class TaskLinkedItem(models.Model):
    """
    🚀 THE MAGIC LINKER: This allows a task to attach specific rows from ANY table.
    Example: Attaching 5 specific Timesheet IDs to a Validation Task.
    """
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='linked_items')
    
    # The Generic Foreign Key setup
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey('content_type', 'object_id')
    
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'tasks'
        unique_together = ('task', 'content_type', 'object_id') # Prevent linking the same item twice to one task


class TaskActivityLog(models.Model):
    """🚀 AUDIT TRAIL: Records every action for Performance Tracking."""
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='activity_logs')
    actor = models.ForeignKey(Employee, on_delete=models.CASCADE)
    action_type = models.CharField(max_length=100, help_text="e.g., 'CREATED', 'STATUS_CHANGED', 'TAT_CHALLENGED', 'DELEGATED'")
    description = models.TextField(help_text="Detailed description of what happened")
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'tasks'
        ordering = ['-timestamp']


class TaskComment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(Employee, on_delete=models.CASCADE)
    content = models.TextField()
    is_manager_review = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'tasks'
        ordering = ['created_at']


class TaskAttachment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='attachments')
    uploaded_by = models.ForeignKey(Employee, on_delete=models.CASCADE)
    file = models.FileField(upload_to='tasks/attachments/%Y/%m/')
    file_name = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        app_label = 'tasks'