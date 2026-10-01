# C:\Users\dharminder.singh\Documents\AgencyOS\management\models.py

from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User

class UserModulePermission(models.Model):
    """
    Granular module-level access rights scoped inside the active tenant schema.
    Moved here to resolve Foreign Key isolation issues with auth.User.
    """
    ACCESS_LEVELS = [
        ('none', 'No Access'),
        ('view', 'View Only'),
        ('edit', 'View & Add/Edit'),
        ('full', 'Full (Inc. Delete)'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='module_permissions')
    module_name = models.CharField(max_length=50) # e.g., 'payroll', 'billing', 'employees'
    access_level = models.CharField(max_length=10, choices=ACCESS_LEVELS, default='none')

    class Meta:
        # A user can only have one permission record per module
        unique_together = ('user', 'module_name')

    def __str__(self):
        return f"{self.user.username} - {self.module_name}: {self.access_level}"

class OnboardingRequest(models.Model):
    # --- Enums ---
    JOB_TYPE_CHOICES = [
        ('FTE', 'Full Time Employee (FTE)'),
        ('Freelance', 'Freelancer'),
        ('Contractual', 'Contractual'),
        ('Vendor', 'Vendor Resource'),
        ('Remote', 'Remote Staff'),
    ]

    LAPTOP_CHOICES = [
        ('Windows', 'Windows Laptop'),
        ('Macbook', 'Macbook'),
        ('Chromebook', 'Chromebook'),
        ('Linux', 'Linux Machine'),
    ]

    STAGE_CHOICES = [
        ('Draft', 'Draft / Initiated'),
        ('L1_Approval', 'Pending Reporting Manager Approval'),
        ('L2_Approval', 'Pending Super Manager Approval'),
        ('Doc_Verification', 'Documentation Verification'),
        ('IT_Provisioning', 'IT Asset Provisioning'),
        ('Active', 'Day 1 / Activation'), 
        ('Onboarded', 'Onboarding Complete'),
        ('Rejected', 'Rejected'),
    ]

    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('Approved', 'Approved'),
        ('Rejected', 'Rejected'),
        ('Correction', 'Correction Needed'),
    ]

    # --- PAYROLL ENUMS ---
    SALARY_TYPE_CHOICES = [
        ('Monthly', 'Monthly Fixed (CTC)'),
        ('Hourly', 'Hourly Rate'),
    ]
    
    CURRENCY_CHOICES = [
        ('INR', 'INR (₹)'),
        ('USD', 'USD ($)'),
        ('EUR', 'EUR (€)'),
        ('GBP', 'GBP (£)'),
    ]

    # --- 1. Candidate Details ---
    candidate_name = models.CharField(max_length=255)
    dob = models.DateField(verbose_name="Date of Birth")
    mobile_number = models.CharField(max_length=20)
    personal_email = models.EmailField(unique=True)
    current_address = models.TextField()
    current_city = models.CharField(max_length=100)

    # --- 2. Job Offer & Commercials ---
    job_type = models.CharField(max_length=50, choices=JOB_TYPE_CHOICES, default='FTE')
    tentative_doj = models.DateField(verbose_name="Tentative Date of Joining")
    
    # PAYROLL FIELDS
    salary_type = models.CharField(max_length=20, choices=SALARY_TYPE_CHOICES, default='Monthly')
    currency = models.CharField(max_length=10, choices=CURRENCY_CHOICES, default='INR')
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    
    current_ctc = models.DecimalField(max_digits=12, decimal_places=2)
    offered_ctc = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    bonus_type = models.CharField(max_length=100, blank=True, null=True)
    bonus_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    billable = models.BooleanField(default=True)
    notice_period_days = models.IntegerField(default=30)
    shift_timings = models.CharField(max_length=100, default="General Shift (9-6)")

    # --- 3. Managers & Approval Hierarchy ---
    reporting_manager = models.ForeignKey(User, related_name='l1_requests', on_delete=models.SET_NULL, null=True)
    super_manager = models.ForeignKey(User, related_name='l2_requests', on_delete=models.SET_NULL, null=True)
    
    l1_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    l1_rejection_reason = models.TextField(blank=True, null=True)
    l1_action_date = models.DateTimeField(null=True, blank=True)

    l2_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    l2_rejection_reason = models.TextField(blank=True, null=True)
    l2_action_date = models.DateTimeField(null=True, blank=True)

    # --- 4. DOCUMENTATION PHASE ---
    docs_uploaded = models.BooleanField(default=False) # Tracks Rule B logic
    aadhaar_card = models.FileField(upload_to='docs/aadhaar/', blank=True, null=True)
    pan_card = models.FileField(upload_to='docs/pan/', blank=True, null=True)
    passport_photo = models.FileField(upload_to='docs/photo/', blank=True, null=True)
    uan_card = models.FileField(upload_to='docs/uan/', blank=True, null=True)
    passport = models.FileField(upload_to='docs/passport/', blank=True, null=True)
    education_10th = models.FileField(upload_to='docs/edu/10/', blank=True, null=True)
    education_12th = models.FileField(upload_to='docs/edu/12/', blank=True, null=True)
    graduation_cert = models.FileField(upload_to='docs/edu/grad/', blank=True, null=True)
    voter_id = models.FileField(upload_to='docs/voter/', blank=True, null=True)
    driver_license = models.FileField(upload_to='docs/dl/', blank=True, null=True)
    
    bank_account_number = models.CharField(max_length=50, blank=True, null=True)
    ifsc_code = models.CharField(max_length=20, blank=True, null=True)

    assigned_verifiers = models.ManyToManyField(User, related_name='verification_tasks', blank=True)
    doc_verification_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    doc_remarks = models.TextField(blank=True, null=True)

    # --- 5. IT ASSETS ---
    laptop_type = models.CharField(max_length=50, choices=LAPTOP_CHOICES, default='Windows')
    laptop_serial = models.CharField(max_length=100, blank=True, null=True)
    
    keyboard_assigned = models.BooleanField(default=False)
    keyboard_serial = models.CharField(max_length=100, blank=True, null=True)
    
    mouse_assigned = models.BooleanField(default=False)
    mouse_serial = models.CharField(max_length=100, blank=True, null=True)
    
    charger_assigned = models.BooleanField(default=False)
    charger_serial = models.CharField(max_length=100, blank=True, null=True)
    
    monitor_assigned = models.BooleanField(default=False)
    monitor_serial = models.CharField(max_length=100, blank=True, null=True)
    
    other_asset_assigned = models.BooleanField(default=False)
    other_asset_detail = models.CharField(max_length=200, blank=True, null=True)

    manager_remarks = models.TextField(blank=True, null=True)

    # --- 6. DAY 1 / FINAL ACTIVATION ---
    employee_id = models.CharField(max_length=50, blank=True, null=True)
    vendiman_card_id = models.CharField(max_length=50, blank=True, null=True)
    
    access_card_assigned = models.BooleanField(default=False)
    access_card_serial = models.CharField(max_length=50, blank=True, null=True)

    company_email = models.EmailField(blank=True, null=True)
    
    joining_confirmed = models.BooleanField(default=False)
    welcome_email_sent = models.BooleanField(default=False)

    # --- 7. Operations ---
    office_location = models.CharField(max_length=100, default="Head Office")
    client_account = models.CharField(max_length=100, blank=True, null=True)
    project_name = models.CharField(max_length=100, blank=True, null=True)
    
    # --- 8. Workflow Engine ---
    current_stage = models.CharField(max_length=50, choices=STAGE_CHOICES, default='Draft')
    history_log = models.TextField(default="")
    
    # Workflow Tracking for Edit/Undo
    created_by = models.ForeignKey(User, related_name='created_onboarding_requests', on_delete=models.SET_NULL, null=True, blank=True)
    last_action_by = models.ForeignKey(User, related_name='last_actions', on_delete=models.SET_NULL, null=True, blank=True)
    previous_stage = models.CharField(max_length=50, blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.candidate_name}"
        
    def add_history(self, user, action, remark=""):
        timestamp = timezone.now().strftime("%d-%b-%Y %I:%M %p")
        entry = f"[{timestamp}] {user}: {action}"
        if remark:
            entry += f" - Remark: {remark}"
        self.history_log = entry + "\n" + self.history_log
        self.save()