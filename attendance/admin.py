from django.contrib import admin
from django.utils.timezone import now
from .models import AttendanceSettings, LeaveRequest, TimesheetEntry, DailyAttendance, LeaveType, LeaveBalance

# --- 1. Master Config Admin (NEW) ---
@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'default_annual_quota', 'is_monthly_accrual')
    help_text = "Define leave rules here (e.g. CL=5, EL=15)"

# --- 2. Employee Balance Admin (NEW) ---
@admin.register(LeaveBalance)
class LeaveBalanceAdmin(admin.ModelAdmin):
    list_display = ('employee', 'leave_type', 'balance', 'last_accrual_run')
    list_filter = ('leave_type', 'employee')
    search_fields = ('employee__first_name',)
    list_editable = ('balance',) # Allows you to manually fix balances if needed

# --- 3. Settings Admin (UPDATED) ---
@admin.register(AttendanceSettings)
class AttendanceSettingsAdmin(admin.ModelAdmin):
    # Added 'is_timesheet_mandatory' so you can control the Timesheet Widget
    list_display = ('employee', 'is_clockin_mandatory', 'is_timesheet_mandatory')
    list_editable = ('is_clockin_mandatory', 'is_timesheet_mandatory') 
    search_fields = ('employee__first_name',)

# --- 4. Leave Admin (YOUR CUSTOM LOGIC PRESERVED) ---
@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ('employee', 'leave_type', 'start_date', 'end_date', 'status', 'approved_by')
    list_filter = ('status', 'leave_type', 'start_date')
    search_fields = ('employee__first_name', 'employee__employee_id')
    
    fieldsets = (
        ('Request Details', {
            'fields': ('employee', 'leave_type', ('start_date', 'end_date'), 'reason')
        }),
        ('Approval Status', {
            'fields': ('status', 'approved_by', 'approval_date'),
        }),
    )

    def save_model(self, request, obj, form, change):
        """
        Smart Logic:
        1. Capture who raised the request (Audit).
        2. If a Superuser/Manager creates it, Auto-Approve it immediately.
        """
        if not obj.pk: # Only on creation
            obj.requested_by = request.user
            
            # If the creator is a Superuser (Manager), Auto-Approve
            if request.user.is_superuser:
                obj.status = 'APPROVED'
                obj.approved_by = request.user
                obj.approval_date = now()
        
        # If status is manually changed to APPROVED by anyone in admin, capture stamp
        if obj.status == 'APPROVED' and not obj.approved_by:
            obj.approved_by = request.user
            obj.approval_date = now()

        super().save_model(request, obj, form, change)

# --- 5. Timesheet Admin (YOUR CUSTOM LOGIC PRESERVED) ---
@admin.register(TimesheetEntry)
class TimesheetEntryAdmin(admin.ModelAdmin):
    list_display = ('employee', 'date', 'project', 'hours_worked', 'status')
    list_filter = ('project', 'status', 'date')
    search_fields = ('employee__first_name', 'task_description')
    list_editable = ('status',) # Allows Manager to bulk approve from the list view

    actions = ['approve_selected']

    def approve_selected(self, request, queryset):
        # Bulk Action to Approve multiple timesheets
        queryset.update(status='APPROVED', is_locked=True)
    approve_selected.short_description = "Approve selected timesheets"

# --- 6. Daily Attendance ---
@admin.register(DailyAttendance)
class DailyAttendanceAdmin(admin.ModelAdmin):
    list_display = ('employee', 'date', 'clock_in', 'clock_out')
    list_filter = ('date',)