# C:\Users\dharminder.singh\Documents\AgencyOS\employees\forms.py

from django import forms
from .models import Employee, AppraisalHistory

class EmployeeForm(forms.ModelForm):
    is_clockin_mandatory = forms.BooleanField(required=False, label="Must Clock In/Out?", initial=True)
    is_timesheet_mandatory = forms.BooleanField(required=False, label="Must Fill Timesheet?", initial=False)
    is_upload_mandatory = forms.BooleanField(required=False, label="Must Upload Timesheet?", initial=False)

    class Meta:
        model = Employee
        # Exclude old offered_ctc if it lingers in DB, strictly use new fields
        exclude = ['user', 'created_at', 'offered_ctc']
        
        widgets = {
            'dob': forms.DateInput(attrs={'type': 'date'}),
            'joining_date': forms.DateInput(attrs={'type': 'date'}),
            'exit_date': forms.DateInput(attrs={'type': 'date'}),
            'current_address': forms.Textarea(attrs={'rows': 3}),
            'manager': forms.Select(attrs={'class': 'form-select'}), 
            'annual_ctc': forms.NumberInput(attrs={'readonly': 'readonly', 'class': 'bg-light'}), 
            'offered_annual_ctc': forms.NumberInput(attrs={'readonly': 'readonly', 'class': 'bg-light'}), 
        }
    
    def __init__(self, *args, **kwargs):
        # 🛡️ SECURITY FIX: Extract financial clearance flag before standard initialization
        can_view_financials = kwargs.pop('can_view_financials', False)
        
        super(EmployeeForm, self).__init__(*args, **kwargs)
        
        # 🛡️ SECURITY FIX: Dynamically annihilate PII & Financial fields if unauthorized.
        # This prevents the data from ever being rendered in HTML or accepted via POST mass-assignment.
        if not can_view_financials:
            sensitive_fields = [
                'salary_type', 'currency', 'offered_monthly_ctc', 'offered_annual_ctc',
                'hourly_rate', 'monthly_ctc', 'bonus_type', 'bonus_amount', 'annual_ctc',
                'bank_name', 'account_number', 'ifsc_code'
            ]
            for field in sensitive_fields:
                if field in self.fields:
                    del self.fields[field]
        
        for field_name, field in self.fields.items():
            if field_name in ['is_billable', 'is_clockin_mandatory', 'is_timesheet_mandatory', 'is_upload_mandatory']:
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                if 'class' in field.widget.attrs:
                    if 'form-control' not in field.widget.attrs['class']:
                        field.widget.attrs['class'] += ' form-control'
                else:
                    field.widget.attrs['class'] = 'form-control'


class AppraisalForm(forms.ModelForm):
    class Meta:
        model = AppraisalHistory
        fields = [
            'appraisal_date', 
            'previous_salary_type', 'previous_monthly_ctc', 'previous_hourly_rate',
            'new_salary_type', 'new_monthly_ctc', 'new_hourly_rate', 'new_bonus_type', 'new_bonus_amount',
            'comments'
        ]
        widgets = {
            'appraisal_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'previous_salary_type': forms.TextInput(attrs={'class': 'form-control bg-light', 'readonly': 'readonly'}),
            'previous_monthly_ctc': forms.NumberInput(attrs={'class': 'form-control bg-light', 'readonly': 'readonly'}),
            'previous_hourly_rate': forms.NumberInput(attrs={'class': 'form-control bg-light', 'readonly': 'readonly'}),
            'new_salary_type': forms.Select(attrs={'class': 'form-select'}),
            'new_monthly_ctc': forms.NumberInput(attrs={'class': 'form-control'}),
            'new_hourly_rate': forms.NumberInput(attrs={'class': 'form-control'}),
            'new_bonus_type': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., Performance Bonus'}),
            'new_bonus_amount': forms.NumberInput(attrs={'class': 'form-control'}),
            'comments': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }