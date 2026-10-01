# C:\Users\dharminder.singh\Documents\AgencyOS\management\forms.py

import os
from django import forms
from django.core.exceptions import ValidationError
from .models import OnboardingRequest

# 1. CREATE FORM
class OnboardingForm(forms.ModelForm):
    class Meta:
        model = OnboardingRequest
        fields = [
            'candidate_name', 'dob', 'mobile_number', 'personal_email', 
            'current_address', 'current_city',
            'job_type', 'tentative_doj', 
            'salary_type', 'currency', 'hourly_rate',
            'current_ctc', 'offered_ctc', 'bonus_type', 'bonus_amount',
            'billable', 'notice_period_days', 'shift_timings', 
            'office_location', 'client_account', 'project_name',
            'reporting_manager', 'super_manager'
        ]
        labels = {
            'current_ctc': 'Current CTC (Annual)',
            'offered_ctc': 'Offered CTC (Annual)',
            'bonus_amount': 'Bonus Amount (Annual)',
        }
        
    def __init__(self, *args, **kwargs):
        super(OnboardingForm, self).__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name != 'billable': 
                field.widget.attrs.update({'class': 'form-control'})
        
        self.fields['reporting_manager'].widget.attrs.update({'class': 'form-select'})
        self.fields['super_manager'].widget.attrs.update({'class': 'form-select'})
        self.fields['salary_type'].widget.attrs.update({'class': 'form-select'})
        self.fields['currency'].widget.attrs.update({'class': 'form-select'})
        self.fields['job_type'].widget.attrs.update({'class': 'form-select'})

        self.fields['dob'].widget = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
        self.fields['tentative_doj'].widget = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})

# 2. FULL EDIT FORM
class UpdateOnboardingForm(forms.ModelForm):
    class Meta:
        model = OnboardingRequest
        fields = [
            'candidate_name', 'dob', 'mobile_number', 'personal_email', 
            'current_address', 'current_city',
            'job_type', 'tentative_doj', 
            'salary_type', 'currency', 'hourly_rate',
            'current_ctc', 'offered_ctc', 'bonus_type', 'bonus_amount',
            'billable', 'notice_period_days', 'shift_timings', 
            'office_location', 'client_account', 'project_name',
            'reporting_manager', 'super_manager'
        ]
        labels = {
            'current_ctc': 'Current CTC (Annual)',
            'offered_ctc': 'Offered CTC (Annual)',
            'bonus_amount': 'Bonus Amount (Annual)',
        }

    def __init__(self, *args, **kwargs):
        super(UpdateOnboardingForm, self).__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name != 'billable':
                field.widget.attrs.update({'class': 'form-control'})
        
        self.fields['reporting_manager'].widget.attrs.update({'class': 'form-select'})
        self.fields['super_manager'].widget.attrs.update({'class': 'form-select'})
        self.fields['salary_type'].widget.attrs.update({'class': 'form-select'})
        self.fields['currency'].widget.attrs.update({'class': 'form-select'})
        self.fields['job_type'].widget.attrs.update({'class': 'form-select'})

        self.fields['dob'].widget = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
        self.fields['tentative_doj'].widget = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})

# 3. IT PROVISIONING FORM
class ITProvisioningForm(forms.ModelForm):
    class Meta:
        model = OnboardingRequest
        fields = [
            'laptop_type', 'laptop_serial', 
            'keyboard_assigned', 'keyboard_serial',
            'mouse_assigned', 'mouse_serial',
            'charger_assigned', 'charger_serial',
            'monitor_assigned', 'monitor_serial',
            'other_asset_assigned', 'other_asset_detail',
            'manager_remarks'
        ]

    def __init__(self, *args, **kwargs):
        super(ITProvisioningForm, self).__init__(*args, **kwargs)
        self.fields['laptop_type'].widget.attrs.update({'class': 'form-select'})
        self.fields['laptop_serial'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Laptop Serial Number'})
        
        self.fields['keyboard_serial'].widget.attrs.update({'class': 'form-control mt-2', 'placeholder': 'Keyboard Serial (Optional)'})
        self.fields['mouse_serial'].widget.attrs.update({'class': 'form-control mt-2', 'placeholder': 'Mouse Serial (Optional)'})
        self.fields['charger_serial'].widget.attrs.update({'class': 'form-control mt-2', 'placeholder': 'Charger Serial (Optional)'})
        self.fields['monitor_serial'].widget.attrs.update({'class': 'form-control mt-2', 'placeholder': 'Monitor Serial (Optional)'})
        self.fields['other_asset_detail'].widget.attrs.update({'class': 'form-control mt-2', 'placeholder': 'Enter Asset Name & Serial'})

        for field in ['keyboard_assigned', 'mouse_assigned', 'charger_assigned', 'monitor_assigned', 'other_asset_assigned']:
            self.fields[field].widget.attrs.update({'class': 'form-check-input'})

        self.fields['manager_remarks'].widget.attrs.update({'class': 'form-control', 'rows': 3, 'placeholder': 'Additional IT Notes...'})

# 4. APPROVAL FORM
class ApprovalForm(forms.Form):
    action = forms.ChoiceField(
        choices=[('Approve', 'Approve'), ('Correction', 'Send Back for Correction'), ('Reject', 'Reject')], 
        widget=forms.RadioSelect
    )
    send_back_to = forms.ChoiceField(
        choices=[('Draft', 'Back to TA / Draft'), ('L1_Approval', 'Back to L1 Manager')],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select mt-2'})
    )
    remarks = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}))

# 5. DOC UPLOAD FORM
class DocumentUploadForm(forms.ModelForm):
    class Meta:
        model = OnboardingRequest
        fields = [
            'aadhaar_card', 'pan_card', 'passport_photo', 'uan_card',
            'passport', 'education_10th', 'education_12th', 'graduation_cert',
            'voter_id', 'driver_license', 'bank_account_number', 'ifsc_code', 'assigned_verifiers'
        ]
        
    def __init__(self, *args, **kwargs):
        super(DocumentUploadForm, self).__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name == 'assigned_verifiers':
                field.widget.attrs.update({'class': 'form-select', 'size': '4'}) 
            else:
                field.widget.attrs.update({'class': 'form-control'})

    # 🛡️ SECURITY FIX: RCE & DoS Prevention via Strict File Validation
    def clean(self):
        cleaned_data = super().clean()
        
        # Limit to 5MB
        MAX_UPLOAD_SIZE_MB = 5
        # Only allow images and PDFs
        ALLOWED_EXTENSIONS = ['.pdf', '.jpg', '.jpeg', '.png']
        
        file_fields = [
            'aadhaar_card', 'pan_card', 'passport_photo', 'uan_card',
            'passport', 'education_10th', 'education_12th', 'graduation_cert',
            'voter_id', 'driver_license'
        ]
        
        for field_name in file_fields:
            uploaded_file = cleaned_data.get(field_name)
            if uploaded_file:
                # 1. Size Validation
                if uploaded_file.size > MAX_UPLOAD_SIZE_MB * 1024 * 1024:
                    self.add_error(field_name, f"File size must be under {MAX_UPLOAD_SIZE_MB}MB.")
                
                # 2. Extension Validation
                ext = os.path.splitext(uploaded_file.name)[1].lower()
                if ext not in ALLOWED_EXTENSIONS:
                    self.add_error(field_name, f"Unsupported file type '{ext}'. Only PDF, JPG, and PNG are allowed.")
                    
        return cleaned_data

# 6. DOC VERIFICATION FORM
class DocumentVerificationForm(forms.Form):
    action = forms.ChoiceField(
        choices=[('Approve', 'Approve'), ('Correction', 'Send Back for Correction'), ('Reject', 'Reject')],
        widget=forms.RadioSelect
    )
    send_back_to = forms.ChoiceField(
        choices=[('Draft', 'Back to TA / Draft'), ('L1_Approval', 'Back to L1 Manager'), ('L2_Approval', 'Back to L2 Manager')],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select mt-2'})
    )
    remarks = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}))

# 7. FINAL DAY 1 FORM
class FinalOnboardingForm(forms.ModelForm):
    class Meta:
        model = OnboardingRequest
        fields = [
            'employee_id', 
            'vendiman_card_id', 
            'access_card_assigned', 'access_card_serial',
            'company_email', 
            'joining_confirmed'
        ]

    def __init__(self, *args, **kwargs):
        super(FinalOnboardingForm, self).__init__(*args, **kwargs)
        
        self.fields['employee_id'].widget.attrs.update({'class': 'form-control', 'id': 'emp_id_input', 'placeholder': 'e.g. EMP-001'})
        self.fields['vendiman_card_id'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Enter Serial Number'})
        
        self.fields['access_card_assigned'].widget.attrs.update({'class': 'form-check-input', 'id': 'access_check'})
        self.fields['access_card_serial'].widget.attrs.update({'class': 'form-control mt-2', 'id': 'access_serial', 'placeholder': 'Enter Access Card Serial (Optional)'})
        
        self.fields['company_email'].widget.attrs.update({'class': 'form-control', 'placeholder': 'name@agencyos.com'})
        self.fields['joining_confirmed'].widget.attrs.update({'class': 'form-check-input'})