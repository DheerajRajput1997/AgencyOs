from django import forms
from .models import Client, Project, ProjectAllocation
from employees.models import Employee
from contracts.models import DocumentType

class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = [
            'company_name', 'industry', 'website', 'registration_number', 
            'billing_address', 'gst_vat_number', 'default_currency', 
            'contact_person_name', 'contact_email', 'contact_phone', 'onboarding_status'
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'
        
        # Security/UX: Mandatory fields for formal onboarding
        self.fields['contact_email'].required = True
        self.fields['billing_address'].required = True

    def clean_registration_number(self):
        reg_num = self.cleaned_data.get('registration_number')
        if not reg_num and self.cleaned_data.get('onboarding_status') == 'ACTIVE':
            raise forms.ValidationError("Registration Number is required to set client as ACTIVE.")
        return reg_num

class ProjectForm(forms.ModelForm):
    is_perpetual = forms.BooleanField(required=False, label="Perpetual Project (No Fixed End Date)")
    apply_sow_to_all = forms.BooleanField(required=False, initial=False, label="Tag all active resources to this document.")
    
    master_document_type = forms.ModelChoiceField(
        queryset=DocumentType.objects.all(), required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
        empty_label="-- Select Document Type --"
    )

    specific_resources = forms.ModelMultipleChoiceField(
        queryset=ProjectAllocation.objects.none(), required=False,
        widget=forms.SelectMultiple(attrs={'class': 'form-select searchable-select'})
    )
    add_new_employees = forms.ModelMultipleChoiceField(
        queryset=Employee.objects.none(), required=False,
        widget=forms.SelectMultiple(attrs={'class': 'form-select searchable-select'})
    )
    new_employee_bill_rate = forms.DecimalField(
        max_digits=10, decimal_places=2, required=False, initial=0.00,
        widget=forms.NumberInput(attrs={'placeholder': '0.00', 'class': 'form-control'})
    )
    new_employee_sow = forms.ModelChoiceField(
        queryset=None, required=False,
        empty_label="-- Tag to Newly Uploaded SOW --",
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    class Meta:
        model = Project
        fields = [
            'client', 'project_name', 'sow_number', 'start_date', 'end_date', 
            'billing_type', 'status', 'description', 
            'currency', 'po_number', 'po_value', 'sow_document', 'internal_poc'
        ]
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        }
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields['specific_resources'].queryset = self.instance.allocations.filter(active=True)
            existing_emp_ids = self.instance.allocations.values_list('employee_id', flat=True)
            self.fields['add_new_employees'].queryset = Employee.objects.exclude(id__in=existing_emp_ids).filter(status='ACTIVE')
            from contracts.models import ContractDocument
            self.fields['new_employee_sow'].queryset = ContractDocument.objects.filter(project=self.instance).order_by('-uploaded_at')
        else:
            self.fields['add_new_employees'].queryset = Employee.objects.filter(status='ACTIVE')
            from contracts.models import ContractDocument
            self.fields['new_employee_sow'].queryset = ContractDocument.objects.none()

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('is_perpetual'):
            cleaned_data['end_date'] = None
        return cleaned_data

class AllocationForm(forms.ModelForm):
    class Meta:
        model = ProjectAllocation
        fields = ['employee', 'sow', 'bill_rate', 'start_date', 'end_date', 'active']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        }
        
    def __init__(self, *args, **kwargs):
        project = kwargs.pop('project', None)
        super().__init__(*args, **kwargs)
        if project:
            from contracts.models import ContractDocument
            self.fields['sow'].queryset = ContractDocument.objects.filter(project=project)
            self.fields['sow'].label = "Assign to Specific SOW / PO"