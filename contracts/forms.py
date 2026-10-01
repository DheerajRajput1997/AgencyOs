from django import forms
from .models import ContractDocument, DocumentType, ContractResource
from employees.models import Employee

class ContractDocumentForm(forms.ModelForm):
    class Meta:
        model = ContractDocument
        fields = ['client', 'project', 'document_type', 'document_number', 'title', 'file', 'start_date', 'end_date', 'is_perpetual']
        widgets = {
            'client': forms.Select(attrs={'class': 'form-select select2'}),
            'project': forms.Select(attrs={'class': 'form-select select2'}),
            'document_type': forms.Select(attrs={'class': 'form-select select2'}), 
            'document_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. PO-10492'}),
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., 2026 Global MSA'}),
            'file': forms.FileInput(attrs={'class': 'form-control'}),
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'is_perpetual': forms.CheckboxInput(attrs={'class': 'form-check-input'})
        }

    def clean(self):
        cleaned_data = super().clean()
        is_perpetual = cleaned_data.get('is_perpetual')
        end_date = cleaned_data.get('end_date')

        if not is_perpetual and not end_date:
            self.add_error('end_date', 'An end date is required unless the contract is marked as Perpetual.')
            
        return cleaned_data


class ContractResourceForm(forms.ModelForm):
    class Meta:
        model = ContractResource
        fields = ['employee', 'start_date', 'end_date', 'currency', 'rate_type', 'bill_rate']
        widgets = {
            'employee': forms.Select(attrs={'class': 'form-select select2'}),
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'currency': forms.Select(attrs={'class': 'form-select'}),
            'rate_type': forms.Select(attrs={'class': 'form-select'}),
            'bill_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'})
        }