from django import forms
from django.forms import inlineformset_factory
from .models import ExpenseClaim, ExpenseItem

class ExpenseClaimForm(forms.ModelForm):
    class Meta:
        model = ExpenseClaim
        fields = ['title', 'currency']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Client Meeting Expenses'}),
            'currency': forms.Select(attrs={'class': 'form-select'}),
        }

class ExpenseItemForm(forms.ModelForm):
    class Meta:
        model = ExpenseItem
        fields = ['bill_date', 'category', 'bill_no', 'amount', 'attachment']
        widgets = {
            'bill_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'bill_no': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional'}),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'attachment': forms.FileInput(attrs={'class': 'form-control'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        category = cleaned_data.get('category')
        amount = cleaned_data.get('amount')

        # Logic: Check if Amount exceeds the Category Limit
        if category and amount:
            if category.max_limit and amount > category.max_limit:
                # This attaches the error specifically to the 'amount' field
                self.add_error('amount', f"Limit exceeded! Max is {category.max_limit}")
        
        return cleaned_data

# The Factory stays the same
ExpenseItemFormSet = inlineformset_factory(
    ExpenseClaim, ExpenseItem,
    form=ExpenseItemForm,
    extra=1,
    can_delete=True
)