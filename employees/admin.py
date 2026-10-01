from django.contrib import admin
from .models import Employee, Department, AppraisalHistory

# --- Inline Table for Appraisal History (Appears at the bottom) ---
class AppraisalInline(admin.TabularInline):
    model = AppraisalHistory
    extra = 0
    # Updated to perfectly match the new AppraisalHistory model fields
    readonly_fields = ('previous_salary_type', 'previous_monthly_ctc', 'previous_hourly_rate')
    classes = ('collapse',) # Makes it collapsible to save space
    verbose_name = "Appraisal / Hike History"
    verbose_name_plural = "Appraisal History"

# --- Main Employee Layout (Styled like Onboarding) ---
@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    # 1. The List View (The Table you see first)
    list_display = (
        'first_name', 
        'last_name', 
        'employee_id', 
        'designation', 
        'status', 
        'joining_date',
        'is_billable'
    )
    
    # 2. Filters (Right Sidebar)
    list_filter = ('status', 'department', 'salary_type', 'is_billable', 'shift_timing')
    
    # 3. Search Bar
    search_fields = ('first_name', 'last_name', 'email', 'employee_id', 'phone', 'laptop_serial')
    
    # 4. The Form Layout (Grouped Sections)
    fieldsets = (
        ('👤 Personal Details', {
            'fields': (
                ('first_name', 'last_name'),
                ('dob', 'phone'),
                ('email', 'personal_email'),
                'current_address',
            )
        }),
        ('💼 Employment & Role', {
            'fields': (
                ('employee_id', 'status'),
                ('designation', 'department'),
                ('manager', 'is_billable'),
                ('joining_date', 'exit_date'),
                'shift_timing',
            )
        }),
        ('⏱️ Attendance & System', {
            'fields': (
                ('is_clockin_mandatory', 'is_timesheet_mandatory'),
            )
        }),
        ('💰 Financials & Banking', {
            'fields': (
                ('salary_type', 'currency'),
                ('monthly_ctc', 'hourly_rate'),
                ('bonus_type', 'bonus_amount'),
                'annual_ctc',
                ('bank_name', 'account_number', 'ifsc_code'),
            )
        }),
        ('💻 Assets & Hardware', {
            'fields': (
                ('laptop_serial', 'access_card_serial'),
                'vendiman_id',
            )
        }),
        ('⚙️ System Access', {
            'fields': ('user', 'created_at'),
            'classes': ('collapse',), # Hidden by default to keep it clean
        }),
    )

    # Read-only fields (Cannot be edited manually to prevent errors)
    # We make annual_ctc read-only because the save() method calculates it automatically
    readonly_fields = ('created_at', 'annual_ctc')

    # Connect the Appraisal History table
    inlines = [AppraisalInline]

# --- Department Master ---
@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name',)