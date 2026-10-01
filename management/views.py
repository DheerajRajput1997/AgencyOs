from django.shortcuts import render, get_object_or_404, redirect
from django.core.paginator import Paginator
from django.utils import timezone
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.utils.http import url_has_allowed_host_and_scheme
from django.db.models import Q

from .models import OnboardingRequest 
from .forms import (
    OnboardingForm, UpdateOnboardingForm, ApprovalForm, 
    DocumentUploadForm, DocumentVerificationForm, ITProvisioningForm, FinalOnboardingForm
)
from employees.models import Employee
from payroll.models import CompensationProfile
from core.mixins import check_module_access

# 🛡️ SECURITY HELPER: Custom Permission Checker
def has_custom_perm(user, perm_name):
    if user.is_superuser or user.is_staff: return True
    try:
        from management.models import UserModulePermission
        perm = UserModulePermission.objects.get(user=user, module_name=perm_name)
        return perm.access_level in ['view', 'edit', 'full']
    except Exception:
        return False

def get_safe_redirect(request, default='dashboard'):
    """Utility to enforce stateful redirection preventing Open Redirects."""
    next_url = request.POST.get('next', request.META.get('HTTP_REFERER'))
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return next_url
    return default

# 1. Dashboard
@login_required
def dashboard(request):
    check_module_access(request, 'management')

    # --- HANDLE POST REQUESTS FOR UNDO AND BYPASS ---
    if request.method == 'POST':
        candidate_id = request.POST.get('candidate_id')
        if candidate_id:
            candidate = get_object_or_404(OnboardingRequest, id=candidate_id)
            
            # SUPERUSER BYPASS LOGIC
            if 'bypass_stage' in request.POST and request.user.is_superuser:
                new_stage = request.POST.get('new_stage')
                if new_stage in dict(OnboardingRequest.STAGE_CHOICES):
                    candidate.current_stage = new_stage
                    candidate.last_action_by = request.user
                    candidate.previous_stage = new_stage
                    candidate.add_history(request.user.username, f"Admin Bypassed Stage to {new_stage}")
                    candidate.save()
                    messages.success(request, f"Request forcefully bypassed to {new_stage}.")
                return redirect(get_safe_redirect(request))
                
            # UNDO/EDIT LAST ACTION LOGIC
            elif 'undo_action' in request.POST:
                if candidate.last_action_by == request.user and candidate.previous_stage:
                    candidate.current_stage = candidate.previous_stage
                    
                    # Reset internal status flags based on stage
                    if candidate.current_stage == 'L1_Approval':
                        candidate.l1_status = 'Pending'
                    elif candidate.current_stage == 'L2_Approval':
                        candidate.l2_status = 'Pending'
                    elif candidate.current_stage == 'Doc_Verification':
                        candidate.docs_uploaded = False
                        candidate.doc_verification_status = 'Pending'

                    candidate.last_action_by = None # Consume the undo
                    candidate.add_history(request.user.username, "Undid previous action, sent back for edit.")
                    candidate.save()
                    messages.success(request, "Action undone. You may now edit your previous submission.")
                else:
                    messages.error(request, "Cannot undo. The case has already progressed or you are not the last actor.")
                return redirect(get_safe_redirect(request))

    # --- GET REQUEST / LISTING LOGIC ---
    stage_filter = request.GET.get('stage')
    queryset = OnboardingRequest.objects.all().order_by('-created_at')
    
    # 🛡️ STRICT ROW-LEVEL SECURITY (Data Isolation)
    if not request.user.is_superuser:
        queryset = queryset.filter(
            Q(created_by=request.user) |
            Q(reporting_manager=request.user) |
            Q(super_manager=request.user) |
            Q(assigned_verifiers=request.user) |
            Q(history_log__icontains=request.user.username)
        ).distinct()
    
    if stage_filter:
        queryset = queryset.filter(current_stage=stage_filter)
        
    paginator = Paginator(queryset, 10) 
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    # 🛡️ SECURITY FIX: Evaluate the exact required permission for Syncing.
    can_sync = has_custom_perm(request.user, 'view_financials') or request.user.is_superuser
    
    return render(request, 'management/dashboard.html', {
        'page_obj': page_obj, 
        'current_filter': stage_filter,
        'can_sync_employee': can_sync
    })

# 2. Add Request
@login_required
def add_request(request):
    check_module_access(request, 'management', requires_edit=True)
    if request.method == 'POST':
        form = OnboardingForm(request.POST)
        if form.is_valid():
            candidate = form.save(commit=False)
            candidate.current_stage = 'L1_Approval'
            candidate.created_by = request.user
            candidate.last_action_by = request.user
            candidate.previous_stage = 'Draft'
            candidate.add_history(request.user.username, "Onboarding Initiated")
            candidate.save()
            messages.success(request, "Onboarding request created successfully.")
            return redirect(get_safe_redirect(request))
    else:
        form = OnboardingForm()
    return render(request, 'management/add_request.html', {'form': form})

# 3. Edit Request
@login_required
def edit_request(request, id):
    check_module_access(request, 'management', requires_edit=True)
    
    # 🛡️ SECURITY: Implicit IDOR protection via queryset scoping below
    queryset = OnboardingRequest.objects.all()
    if not request.user.is_superuser:
        queryset = queryset.filter(
            Q(created_by=request.user) | Q(reporting_manager=request.user) | Q(super_manager=request.user) | Q(assigned_verifiers=request.user)
        ).distinct()
    
    onboarding = get_object_or_404(queryset, id=id)

    if onboarding.current_stage != 'Draft' and not request.user.is_superuser:
        messages.error(request, "Core details are locked. Only Super Admins can force an edit.")
        return redirect(get_safe_redirect(request))

    if request.method == 'POST':
        form = UpdateOnboardingForm(request.POST, instance=onboarding)
        if form.is_valid():
            form.save()
            messages.success(request, "Candidate details updated.")
            return redirect(get_safe_redirect(request))
    else:
        form = UpdateOnboardingForm(instance=onboarding)

    return render(request, 'management/edit_request.html', {
        'form': form, 
        'candidate': onboarding
    })


# 4. Manager Approval
@login_required
def approval_view(request, id):
    check_module_access(request, 'management')
    candidate = get_object_or_404(OnboardingRequest, id=id)
    
    # 🛑 RULE A GATEKEEPING & STATE MACHINE LOCK
    can_take_action = False
    if candidate.current_stage == 'L1_Approval' and request.user == candidate.reporting_manager:
        can_take_action = True
    elif candidate.current_stage == 'L2_Approval' and request.user == candidate.super_manager:
        can_take_action = True
        
    if request.method == 'POST':
        # 🛡️ SECURITY FIX: Prevents URL bypass and validates identity simultaneously.
        if not can_take_action:
            raise PermissionDenied("State Machine Lock: You cannot approve this request right now. It is either not at your approval stage, or you are not the assigned manager.")
            
        form = ApprovalForm(request.POST)
        if form.is_valid():
            action = form.cleaned_data['action']
            remarks = form.cleaned_data['remarks']
            send_back_to = form.cleaned_data['send_back_to']
            actor = f"Manager ({request.user.username})"
            
            candidate.previous_stage = candidate.current_stage
            candidate.last_action_by = request.user
            
            if action == 'Correction':
                target_stage = send_back_to if send_back_to else 'Draft'
                candidate.current_stage = target_stage
                if target_stage == 'Draft':
                    candidate.l1_status = 'Pending'
                candidate.add_history(actor, f"Sent back to {target_stage} for Correction", remarks)
            
            elif candidate.current_stage == 'L1_Approval':
                if action == 'Approve':
                    candidate.l1_status = 'Approved'
                    candidate.current_stage = 'L2_Approval'
                    candidate.add_history(actor, "Approved L1", remarks)
                elif action == 'Reject':
                    candidate.l1_status = 'Rejected'
                    candidate.current_stage = 'Rejected'
                    candidate.add_history(actor, "Rejected entirely at L1", remarks)

            elif candidate.current_stage == 'L2_Approval':
                if action == 'Approve':
                    candidate.l2_status = 'Approved'
                    candidate.current_stage = 'Doc_Verification'
                    candidate.add_history(actor, "Approved L2", remarks)
                elif action == 'Reject':
                    candidate.l2_status = 'Rejected'
                    candidate.current_stage = 'Rejected'
                    candidate.add_history(actor, "Rejected entirely at L2", remarks)
            
            candidate.save()
            messages.success(request, f"Action successfully recorded for {candidate.candidate_name}.")
            return redirect(get_safe_redirect(request))
    else:
        form = ApprovalForm()

    return render(request, 'management/approval_screen.html', {
        'candidate': candidate,
        'form': form,
        'can_take_action': can_take_action
    })


# 5. Document Process
@login_required
def doc_process_view(request, id):
    check_module_access(request, 'management', requires_edit=True)
    candidate = get_object_or_404(OnboardingRequest, id=id)
    
    # 🛡️ SECURITY FIX: State Machine Lock
    if candidate.current_stage != 'Doc_Verification' and not request.user.is_superuser:
        raise PermissionDenied(f"State Machine Lock: Candidate is currently in '{candidate.current_stage}', not Document Verification.")
        
    is_verifier = request.user in candidate.assigned_verifiers.all()
    
    if request.method == 'POST':
        if 'upload_docs' in request.POST:
            if candidate.docs_uploaded and candidate.doc_verification_status != 'Correction':
                raise PermissionDenied("Documents are already uploaded and pending verification.")
                
            upload_form = DocumentUploadForm(request.POST, request.FILES, instance=candidate)
            if upload_form.is_valid():
                upload_form.save()
                candidate.docs_uploaded = True
                candidate.doc_verification_status = 'Pending'
                candidate.previous_stage = candidate.current_stage
                candidate.last_action_by = request.user
                candidate.add_history(request.user.username, "Documents Uploaded")
                candidate.save()
                messages.success(request, "Documents uploaded successfully. Window locked for verification.")
                return redirect(get_safe_redirect(request))
                
        elif 'verify_docs' in request.POST:
            if not is_verifier:
                raise PermissionDenied("You are not an assigned document verifier.")
            if not candidate.docs_uploaded:
                raise PermissionDenied("Cannot verify. Documents have not been uploaded yet.")
                
            verify_form = DocumentVerificationForm(request.POST)
            if verify_form.is_valid():
                action = verify_form.cleaned_data['action']
                remarks = verify_form.cleaned_data['remarks']
                send_back_to = verify_form.cleaned_data['send_back_to']
                user = request.user.username
                
                candidate.previous_stage = candidate.current_stage
                candidate.last_action_by = request.user
                
                if action == 'Approve':
                    candidate.doc_verification_status = 'Approved'
                    candidate.current_stage = 'IT_Provisioning'
                    candidate.add_history(user, "Docs Approved", remarks)
                elif action == 'Correction':
                    target_stage = send_back_to if send_back_to else 'Draft'
                    candidate.doc_verification_status = 'Correction'
                    candidate.docs_uploaded = False # Re-open upload window
                    candidate.current_stage = target_stage
                    candidate.add_history(user, f"Sent back to {target_stage} for Document Correction", remarks)
                elif action == 'Reject':
                    candidate.doc_verification_status = 'Rejected'
                    candidate.current_stage = 'Rejected'
                    candidate.add_history(user, "Docs Rejected (Failed Verification)", remarks)
                    
                candidate.save()
                messages.success(request, "Verification status updated.")
                return redirect(get_safe_redirect(request))

    else:
        upload_form = DocumentUploadForm(instance=candidate)
        verify_form = DocumentVerificationForm()

    return render(request, 'management/doc_process.html', {
        'candidate': candidate,
        'upload_form': upload_form,
        'verify_form': verify_form,
        'is_verifier': is_verifier,
    })


# 6. IT Provisioning
@login_required
def it_provisioning_view(request, id):
    check_module_access(request, 'management', requires_edit=True)
    candidate = get_object_or_404(OnboardingRequest, id=id)
    
    # 🛡️ SECURITY FIX: State Machine Lock
    if candidate.current_stage != 'IT_Provisioning' and not request.user.is_superuser:
        raise PermissionDenied(f"State Machine Lock: Candidate is currently in '{candidate.current_stage}'. IT Provisioning is locked.")
        
    if request.method == 'POST':
        form = ITProvisioningForm(request.POST, instance=candidate)
        if form.is_valid():
            candidate = form.save(commit=False)
            candidate.previous_stage = candidate.current_stage
            candidate.current_stage = 'Active' 
            candidate.last_action_by = request.user
            candidate.add_history(request.user.username, f"Assets Assigned: {candidate.laptop_serial}")
            candidate.save()
            messages.success(request, "IT Provisioning completed.")
            return redirect(get_safe_redirect(request))
    else:
        form = ITProvisioningForm(instance=candidate)
        
    return render(request, 'management/it_provisioning.html', {
        'candidate': candidate,
        'form': form
    })

# 7. FINAL ONBOARDING
@login_required
def final_onboarding_view(request, id):
    check_module_access(request, 'management', requires_edit=True)
    candidate = get_object_or_404(OnboardingRequest, id=id)
    
    # 🛡️ SECURITY FIX: State Machine Lock
    if candidate.current_stage not in ['Active', 'Onboarded'] and not request.user.is_superuser:
        raise PermissionDenied("State Machine Lock: Final onboarding actions are locked until IT Provisioning is complete.")
        
    if request.method == 'POST':
        if 'trigger_email' in request.POST:
            candidate.welcome_email_sent = True
            candidate.add_history(request.user.username, "Welcome Email Triggered")
            candidate.save()
            messages.success(request, "Welcome email sent successfully.")
            return redirect('final_onboarding_view', id=id)

        form = FinalOnboardingForm(request.POST, instance=candidate)
        if form.is_valid():
            candidate = form.save(commit=False)
            if candidate.joining_confirmed:
                candidate.previous_stage = candidate.current_stage
                candidate.current_stage = 'Onboarded'
                candidate.last_action_by = request.user
                candidate.add_history(request.user.username, "Onboarding Complete - Employee Active")
            candidate.save()
            messages.success(request, "Candidate marked as fully onboarded.")
            return redirect(get_safe_redirect(request))
    else:
        form = FinalOnboardingForm(instance=candidate)

    return render(request, 'management/final_onboarding.html', {
        'candidate': candidate,
        'form': form
    })

# 8. SOW PDF
@login_required
def sow_pdf(request, id):
    check_module_access(request, 'management')
    onboarding = get_object_or_404(OnboardingRequest, id=id)
    context = {
        'candidate': onboarding,
        'manager_name': 'AgencyOS Manager',
        'company_name': 'AgencyOS Inc.',
        'date': onboarding.created_at.date()
    }
    return render(request, 'management/sow.html', context)

# 9. SYNC TO EMPLOYEE MASTER
@login_required
def sync_to_employee_master(request, request_id):
    check_module_access(request, 'management', requires_edit=True)
    
    # 🛡️ SECURITY: Hard PII / Financial Access Check
    if not has_custom_perm(request.user, 'view_financials'):
        messages.error(request, "CRITICAL ALERT: You do not have 'view_financials' permission required to sync CTC data.")
        return redirect(get_safe_redirect(request))

    ob_req = get_object_or_404(OnboardingRequest, id=request_id)
    
    if ob_req.current_stage not in ['Active', 'Onboarded']:
        messages.error(request, "Cannot sync! Candidate is not in 'Active' or 'Onboarded' stage.")
        return redirect(get_safe_redirect(request))

    full_name = ob_req.candidate_name.strip().split(" ")
    first_name = full_name[0]
    last_name = " ".join(full_name[1:]) if len(full_name) > 1 else ""
    
    email_key = ob_req.company_email if ob_req.company_email else ob_req.personal_email

    try:
        from decimal import Decimal
        
        if ob_req.salary_type == 'Monthly':
            annual_ctc = ob_req.offered_ctc if ob_req.offered_ctc else Decimal('0.00')
            base_monthly_rate = annual_ctc / Decimal('12.00')
        else:
            annual_ctc = Decimal('0.00')
            base_monthly_rate = ob_req.hourly_rate if ob_req.hourly_rate else Decimal('0.00')

        employee, created = Employee.objects.update_or_create(
            email=email_key, 
            defaults={
                'employee_id': ob_req.employee_id or "",
                'first_name': first_name,
                'last_name': last_name,
                'personal_email': ob_req.personal_email or "",
                'phone': ob_req.mobile_number or "",
                'dob': ob_req.dob,
                'current_address': ob_req.current_address or "",
                'joining_date': ob_req.tentative_doj,
                'shift_timing': ob_req.shift_timings or "General Shift (9-6)",
                'is_billable': ob_req.billable,
                'status': 'ACTIVE',
                'designation': 'TBD', 
                'account_number': ob_req.bank_account_number or "", 
                'ifsc_code': ob_req.ifsc_code or "", 
                'laptop_serial': ob_req.laptop_serial or "",  
                'access_card_serial': ob_req.access_card_serial or "",
                'vendiman_id': ob_req.vendiman_card_id or "",
                'offered_monthly_ctc': base_monthly_rate,
                'offered_annual_ctc': annual_ctc,
            }
        )

        pay_basis_map = {'Monthly': 'MONTHLY', 'Hourly': 'HOURLY'}
        worker_type_map = {
            'FTE': 'FTE',
            'Freelance': 'FREELANCER',
            'Contractual': 'CONTRACTOR',
            'Vendor': 'VENDOR',
            'Remote': 'CONTRACTOR'
        }

        profile, p_created = CompensationProfile.objects.update_or_create(
            employee=employee,
            defaults={
                'worker_type': worker_type_map.get(ob_req.job_type, 'FTE'),
                'pay_basis': pay_basis_map.get(ob_req.salary_type, 'MONTHLY'),
                'currency': ob_req.currency or 'INR',
                'base_rate': base_monthly_rate,
            }
        )

        messages.success(request, f"SUCCESS: Synced Employee & Payroll Profile for {ob_req.candidate_name}")

    except Exception as e:
        messages.error(request, f"CRITICAL SYNC ERROR: {str(e)}")

    return redirect(get_safe_redirect(request))