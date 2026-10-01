from django.db import models
from employees.models import Employee

class Resignation(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending Discussion'),
        ('APPROVED', 'Resignation Accepted'),
        ('RETRACTED', 'Retracted'),
        ('COMPLETED', 'Offboarding Finalized'), # ARCHITECTURE FIX: The final closed state
    ]

    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name='resignation')
    reason = models.TextField()
    notice_period_start = models.DateField()
    requested_last_day = models.DateField()
    approved_last_day = models.DateField(null=True, blank=True)
    
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    exit_interview_notes = models.TextField(blank=True)

    def __str__(self):
        return f"Resignation: {self.employee.first_name}"

class ExitTask(models.Model):
    """
    Standard tasks: 'Return Laptop', 'Disable Email', 'Pay Full & Final'.
    """
    resignation = models.ForeignKey(Resignation, on_delete=models.CASCADE, related_name='tasks')
    task_name = models.CharField(max_length=200)
    department_owner = models.CharField(max_length=50, default="HR") # e.g., IT, Admin, Finance
    is_completed = models.BooleanField(default=False)
    completed_on = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.task_name} ({'Done' if self.is_completed else 'Pending'})"