# C:\Users\dharminder.singh\Documents\AgencyOS\communications\models.py

from django.db import models
from employees.models import Employee

class EmailProvider(models.TextChoices):
    GOOGLE = 'GOOGLE', 'Google Workspace'
    MICROSOFT = 'MICROSOFT', 'Microsoft 365 / Outlook'

class EmployeeEmailAccount(models.Model):
    """Stores encrypted OAuth credentials for multiple work emails per employee."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='email_accounts')
    provider = models.CharField(max_length=20, choices=EmailProvider.choices)
    email_address = models.EmailField()
    
    access_token = models.TextField()
    refresh_token = models.TextField(blank=True, null=True)
    token_expiry = models.DateTimeField(blank=True, null=True)
    
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'communications'  # 🛡️ FORCES DJANGO TO RECOGNIZE THE APP
        unique_together = ('employee', 'email_address')

    def __str__(self):
        return f"{self.email_address} ({self.employee.first_name})"

class PinnedEmailThread(models.Model):
    """Stores only emails that are explicitly converted into Tasks."""
    account = models.ForeignKey(EmployeeEmailAccount, on_delete=models.CASCADE, related_name='pinned_threads')
    provider_thread_id = models.CharField(max_length=255, help_text="The Google/Microsoft Thread ID")
    provider_message_id = models.CharField(max_length=255, help_text="The original Message-ID for replying")
    
    subject = models.CharField(max_length=500)
    sender_email = models.EmailField()
    sender_name = models.CharField(max_length=255, blank=True, null=True)
    snippet = models.TextField(blank=True, null=True)
    
    date_received = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'communications'  # 🛡️ FORCES DJANGO TO RECOGNIZE THE APP

    def __str__(self):
        return self.subject