# C:\Users\dharminder.singh\Documents\AgencyOS\attendance\models.py

from django.db import models
from django.contrib.auth.models import User
from employees.models import Employee
from clients.models import Project
from django.utils.timezone import now
from datetime import date, datetime
from decimal import Decimal
from django.core.exceptions import ValidationError
import os
from django.core.validators import FileExtensionValidator

# --- Helper for Tenant-Isolated Uploads ---
def tenant_timesheet_path(instance, filename):
    # Enforces schema isolation for media files
    from django.db import connection
    schema = connection.schema_name
    return f'{schema}/timesheets/{instance.employee.employee_id}/{filename}'

# --- 1. Master Settings ---
class AttendanceSettings(models.Model):
    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name='attendance_settings')
    is_clockin_mandatory = models.BooleanField(default=True, verbose_name="Must Clock In/Out")
    is_timesheet_mandatory = models.BooleanField(default=False, verbose_name="Must Fill Timesheet")
    is_upload_mandatory = models.BooleanField(default=False, verbose_name="Must Upload Timesheet File")
    
    def __str__(self):
        return f"Settings: {self.employee}"

# --- 2. Leave Config ---
class LeaveType(models.Model):
    name = models.CharField(max_length=50)
    code = models.CharField(max_length=10, unique=True)
    default_annual_quota = models.PositiveIntegerField(default=0)
    is_carry_forward = models.BooleanField(default=False)
    is_encashable = models.BooleanField(default=False)
    is_monthly_accrual = models.BooleanField(default=False)
    
    def __str__(self):
        return f"{self.name} ({self.code})"

class LeaveBalance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='leave_balances')
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT)
    balance = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    last_accrual_run = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = ('employee', 'leave_type')

    def __str__(self):
        return f"{self.employee.first_name}: {self.leave_type.code} = {self.balance}"

# --- 3. Leave Requests ---
class LeaveRequest(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending Approval'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='leaves')
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT)
    start_date = models.DateField()
    end_date = models.DateField()
    days_count = models.DecimalField(max_digits=4, decimal_places=1, default=1.0)
    reason = models.TextField()
    
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='raised_leave_requests')
    
    entered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='leaves_entered')
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_leaves')
    approval_date = models.DateTimeField(null=True, blank=True)
    
    # NEW: Temporary Delegation & Rejection Logging
    delegated_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='delegated_leaves')
    manager_comment = models.TextField(blank=True, null=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def calculated_days(self):
        if self.start_date and self.end_date:
            return (self.end_date - self.start_date).days + 1
        return 0

    def __str__(self):
        return f"{self.leave_type.code}: {self.employee}"

# --- 4. Timesheet & Attendance ---
class TimesheetEntry(models.Model):
    STATUS_CHOICES = [('DRAFT', 'Draft'), ('SUBMITTED', 'Submitted'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected')]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='timesheets')
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    hours_worked = models.DecimalField(max_digits=5, decimal_places=2)
    task_description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    is_locked = models.BooleanField(default=False, editable=False)
    
    delegated_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='delegated_timesheets')
    manager_comment = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-date']

    def clean(self):
        super().clean()
        if self.start_time and self.end_time:
            if self.start_time >= self.end_time:
                raise ValidationError({"end_time": "End time must be after the start time."})
            
            overlapping = TimesheetEntry.objects.filter(
                employee=self.employee,
                date=self.date,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time
            ).exclude(status='REJECTED')
            
            if self.pk:
                overlapping = overlapping.exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError("Time entry overlaps with another timesheet for today.")

class UploadedTimesheet(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending Approval'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected')
    ]
    
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='uploaded_timesheets')
    period_start = models.DateField()
    period_end = models.DateField()
    file = models.FileField(
        upload_to=tenant_timesheet_path,
        validators=[FileExtensionValidator(allowed_extensions=['pdf', 'xlsx', 'xls', 'jpg', 'jpeg', 'png'])]
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    
    delegated_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='delegated_uploaded_timesheets')
    manager_comment = models.TextField(blank=True, null=True)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    approval_date = models.DateTimeField(null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.employee.employee_id} ({self.period_start} to {self.period_end})"
        
    def filename(self):
        return os.path.basename(self.file.name)

class DailyAttendance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='daily_attendance')
    date = models.DateField(default=now)
    clock_in = models.DateTimeField(null=True, blank=True)
    clock_out = models.DateTimeField(null=True, blank=True)
    is_present = models.BooleanField(default=True)
    
    class Meta:
        unique_together = ('employee', 'date')

# --- 5. Company Holidays ---
class Holiday(models.Model):
    name = models.CharField(max_length=100)
    date = models.DateField(unique=True)
    is_mandatory = models.BooleanField(default=True, help_text="Uncheck for optional/floating holidays")

    class Meta:
        ordering = ['date']

    def __str__(self):
        return f"{self.name} ({self.date})"