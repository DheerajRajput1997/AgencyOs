from django import forms
from .models import LeaveRequest, UploadedTimesheet
from .utils import get_manageable_employees

class AdminLeaveRequestForm(forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ['employee', 'leave_type', 'start_date', 'end_date', 'reason']
        widgets = {
            'employee': forms.Select(attrs={'class': 'form-select select2-search'}),
            'leave_type': forms.Select(attrs={'class': 'form-select'}),
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'reason': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user:
            self.fields['employee'].queryset = get_manageable_employees(user)

class TimesheetUploadForm(forms.ModelForm):
    class Meta:
        model = UploadedTimesheet
        fields = ['period_start', 'period_end', 'file']
        widgets = {
            'period_start': forms.DateInput(attrs={'type': 'date', 'class': 'form-control', 'required': 'required'}),
            'period_end': forms.DateInput(attrs={'type': 'date', 'class': 'form-control', 'required': 'required'}),
            'file': forms.ClearableFileInput(attrs={'class': 'form-control', 'required': 'required'})
        }