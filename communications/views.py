# C:\Users\dharminder.singh\Documents\AgencyOS\communications\views.py

import os
import requests
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.timezone import now
from .models import EmployeeEmailAccount, EmailProvider

# --- UNIFIED INBOX ENGINE ---

@login_required
def unified_inbox(request):
    """
    Fetches emails SIMULTANEOUSLY from all linked accounts via API.
    Does NOT store raw emails in the DB, ensuring compliance and speed.
    """
    employee = request.user.employee
    linked_accounts = employee.email_accounts.filter(is_active=True)
    
    unified_feed = []
    
    for account in linked_accounts:
        if account.provider == EmailProvider.GOOGLE:
            # 🛡️ LIVE API CALL: Fetch from Gmail
            headers = {'Authorization': f'Bearer {account.access_token}'}
            try:
                # Fetch recent 5 threads
                response = requests.get('https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=5', headers=headers)
                if response.status_code == 200:
                    messages_data = response.json().get('messages', [])
                    for msg in messages_data:
                        # Fetch specific details for each message
                        msg_detail = requests.get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{msg['id']}", headers=headers).json()
                        headers_dict = {h['name']: h['value'] for h in msg_detail['payload']['headers']}
                        
                        unified_feed.append({
                            'account_email': account.email_address,
                            'provider': 'Google',
                            'provider_icon': 'bi-google',
                            'thread_id': msg_detail.get('threadId'),
                            'message_id': headers_dict.get('Message-ID', ''),
                            'subject': headers_dict.get('Subject', '(No Subject)'),
                            'sender': headers_dict.get('From', 'Unknown'),
                            'snippet': msg_detail.get('snippet', ''),
                            'timestamp': headers_dict.get('Date', '') # In production, parse this to datetime for sorting
                        })
            except Exception as e:
                print(f"Gmail Fetch Error: {e}")

        elif account.provider == EmailProvider.MICROSOFT:
            # 🛡️ LIVE API CALL: Fetch from Outlook/Graph API
            headers = {'Authorization': f'Bearer {account.access_token}'}
            try:
                response = requests.get('https://graph.microsoft.com/v1.0/me/messages?$top=5', headers=headers)
                if response.status_code == 200:
                    messages_data = response.json().get('value', [])
                    for msg in messages_data:
                        unified_feed.append({
                            'account_email': account.email_address,
                            'provider': 'Microsoft',
                            'provider_icon': 'bi-microsoft',
                            'thread_id': msg.get('conversationId'),
                            'message_id': msg.get('internetMessageId', ''),
                            'subject': msg.get('subject', '(No Subject)'),
                            'sender': msg.get('from', {}).get('emailAddress', {}).get('name', 'Unknown'),
                            'snippet': msg.get('bodyPreview', ''),
                            'timestamp': msg.get('receivedDateTime', '')
                        })
            except Exception as e:
                print(f"Microsoft Fetch Error: {e}")

    # Sort the unified feed (assuming strings for MVP, implement datetime parsing in prod)
    # unified_feed.sort(key=lambda x: x['timestamp'], reverse=True)

    return render(request, 'communications/unified_inbox.html', {
        'linked_accounts': linked_accounts,
        'unified_feed': unified_feed
    })

# --- OAUTH 2.0 GATEWAYS (PLACEHOLDERS FOR NOW) ---

@login_required
def oauth_connect_google(request):
    """Redirects user to Google's Consent Screen."""
    # TODO: Build standard OAuth 2.0 URL using os.environ.get('GOOGLE_CLIENT_ID')
    messages.info(request, "Google OAuth redirect initialized (Pending Console Setup).")
    return redirect('unified_inbox')

@login_required
def oauth_callback_google(request):
    """Receives token from Google, saves to EmployeeEmailAccount."""
    # TODO: Exchange request.GET.get('code') for Access Token
    return redirect('unified_inbox')

@login_required
def oauth_connect_microsoft(request):
    """Redirects user to Microsoft's Consent Screen."""
    # TODO: Build standard OAuth 2.0 URL using os.environ.get('MICROSOFT_CLIENT_ID')
    messages.info(request, "Microsoft OAuth redirect initialized (Pending Console Setup).")
    return redirect('unified_inbox')

@login_required
def oauth_callback_microsoft(request):
    """Receives token from Microsoft, saves to EmployeeEmailAccount."""
    return redirect('unified_inbox')

@login_required
def disconnect_account(request, account_id):
    account = EmployeeEmailAccount.objects.get(id=account_id, employee=request.user.employee)
    account.is_active = False # Soft delete
    account.save()
    messages.success(request, f"Disconnected {account.email_address}.")
    return redirect('unified_inbox')