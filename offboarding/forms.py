# C:\Users\dharminder.singh\Documents\AgencyOS\offboarding\forms.py

from django import forms
from .models import Resignation
from employees.models import Employee

class ResignationForm(forms.ModelForm):
    NOTICE_CHOICES = [
        ('', '-- Manual --'),
        ('1', '1 Month Notice'),
        ('2', '2 Months Notice'),
        ('3', '3 Months Notice'),
    ]
    notice_duration = forms.ChoiceField(
        choices=NOTICE_CHOICES, required=False, label="Standard Notice Period",
        widget=forms.Select(attrs={'class': 'form-select bg-light border-primary'})
    )
    
    calculated_lwd = forms.DateField(
        required=False, label="Calculated LWD",
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control bg-light text-muted', 'readonly': 'readonly'})
    )

    class Meta:
        model = Resignation
        fields = ['employee', 'notice_period_start', 'requested_last_day', 'reason']
        widgets = {
            'employee': forms.Select(attrs={'class': 'form-select select2-employee'}),
            'notice_period_start': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'requested_last_day': forms.DateInput(attrs={'type': 'date', 'class': 'form-control border-danger'}),
            'reason': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Please document the reason for leaving...'}),
        }

    def __init__(self, *args, **kwargs):
        # 🛡️ SECURITY FIX: Accept bounded queryset from the RBAC controller
        manageable_employees = kwargs.pop('manageable_employees', None)
        super(ResignationForm, self).__init__(*args, **kwargs)
        
        qs = Employee.objects.exclude(status__in=['EXIT', 'NOTICE'])
        if manageable_employees is not None:
            qs = qs.filter(id__in=manageable_employees.values_list('id', flat=True))
            
        self.fields['employee'].queryset = qs


class ApprovalForm(forms.ModelForm):
    class Meta:
        model = Resignation
        fields = ['status', 'approved_last_day', 'exit_interview_notes']
        widgets = {
            'status': forms.Select(attrs={'class': 'form-select fw-bold'}),
            'approved_last_day': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'exit_interview_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
        }