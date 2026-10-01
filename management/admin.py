from django.contrib import admin
from .models import OnboardingRequest

@admin.register(OnboardingRequest)
class OnboardingRequestAdmin(admin.ModelAdmin):
    # Columns to show in the list view
    list_display = (
        'candidate_name', 
        'job_type', 
        'current_stage',
        'tentative_doj', 
        'offered_ctc'
    )
    
    # Filters sidebar
    list_filter = ('job_type', 'current_stage', 'billable', 'office_location')
    
    # Search bar
    search_fields = ('candidate_name', 'personal_email', 'mobile_number', 'client_account')

    # Layout for the "Add/Edit" page
    fieldsets = (
        ('Candidate Details', {
            'fields': (
                'candidate_name', 'dob', 'mobile_number', 'personal_email', 
                'current_address', 'current_city'
            )
        }),
        ('Job Offer & Commercials', {
            'fields': (
                'job_type', 'tentative_doj', 'current_ctc', 'offered_ctc',
                'bonus_type', 'bonus_amount', 'billable', 
                'notice_period_days', 'shift_timings'
            )
        }),
        ('Operations', {
            'fields': (
                'office_location', 'client_account', 'project_name',
                'manager_remarks', 'generated_employee_code'
            )
        }),
        ('IT Assets', {
            'fields': (
                'laptop_type', 'laptop_serial', 
                'access_card_id'
            )
        }),
        ('Workflow', {
            'fields': ('current_stage', 'doc_approval_action', 'it_action')
        })
    )