# C:\Users\dharminder.singh\Documents\AgencyOS\contracts\views.py

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.timezone import now
from django.http import HttpResponse, JsonResponse
from django.db.models import Q
from django.core.exceptions import PermissionDenied
from django.apps import apps # 🛡️ Native App Registry

from openpyxl import Workbook
from openpyxl.styles import Font

from .models import ContractDocument, DocumentType, ContractResource
from .forms import ContractDocumentForm
from core.mixins import check_module_access

# --- 🛡️ SECURITY HELPER: MATRIX RBAC CHECK ---
def get_contracts_access_level(user):
    if user.is_superuser or user.is_staff:
        return 'full'
    try:
        UserModulePermission = apps.get_model('management', 'UserModulePermission')
        perm = UserModulePermission.objects.get(user=user, module_name='contracts')
        return perm.access_level
    except Exception:
        return 'none'

def get_accessible_contracts(user, access_level):
    if access_level in ['edit', 'full']:
        return ContractDocument.objects.select_related('client', 'project', 'document_type')
    
    if hasattr(user, 'employee'):
        return ContractDocument.objects.select_related('client', 'project', 'document_type').filter(
            project__internal_poc=user.employee
        )
    return ContractDocument.objects.none()

def _process_contract_resources(request, contract_doc):
    """🛡️ Sub-routine to parse dynamic POST arrays and save resource allocations"""
    group_count = int(request.POST.get('resource_group_count', 0) or 0)
    for i in range(1, group_count + 1):
        emp_ids = request.POST.getlist(f'group_employees_{i}')
        if not emp_ids: 
            continue
            
        rate = request.POST.get(f'group_rate_{i}', 0.00)
        start = request.POST.get(f'group_start_{i}')
        end = request.POST.get(f'group_end_{i}')
        is_perp = request.POST.get(f'group_perpetual_{i}') == 'on'
        
        for emp_id in emp_ids:
            ContractResource.objects.create(
                contract=contract_doc,
                employee_id=emp_id,
                bill_rate=rate,
                start_date=start if start else None,
                end_date=None if is_perp else (end if end else None)
            )

@login_required
def contract_dashboard(request):
    check_module_access(request, 'contracts')
    access_level = get_contracts_access_level(request.user)
    if access_level == 'none': raise PermissionDenied("You do not have authorization to view the Contracts Module.")
    can_edit = access_level in ['edit', 'full']

    f_client = request.GET.get('f_client')
    f_project = request.GET.get('f_project')
    f_sort = request.GET.get('f_sort', '-uploaded_at')

    all_docs = get_accessible_contracts(request.user, access_level)
    if f_client: all_docs = all_docs.filter(client_id=f_client)
    if f_project: all_docs = all_docs.filter(project_id=f_project)

    if f_sort == 'expiry_asc': all_docs = all_docs.order_by('is_perpetual', 'end_date')
    elif f_sort == 'expiry_desc': all_docs = all_docs.order_by('is_perpetual', '-end_date')
    elif f_sort == 'project': all_docs = all_docs.order_by('project__project_name', '-uploaded_at')
    else: all_docs = all_docs.order_by('-uploaded_at')
    
    today = now().date()
    expiring_soon_count = expired_count = active_count = 0
    for d in all_docs:
        if not d.is_perpetual and d.end_date:
            days_left = (d.end_date - today).days
            if days_left < 0: expired_count += 1
            elif days_left <= 60: expiring_soon_count += 1
            else: active_count += 1
        else: active_count += 1

    if request.method == 'POST':
        if not can_edit: raise PermissionDenied("You require Edit/Full permissions to upload contracts.")
        form = ContractDocumentForm(request.POST, request.FILES)
        if form.is_valid():
            doc = form.save(commit=False)
            doc.uploaded_by = request.user
            parent_id = request.POST.get('parent_document_id')
            if parent_id: doc.parent_document_id = parent_id
            doc.save()
            
            # Fire resource allocation parsing
            _process_contract_resources(request, doc)
            
            messages.success(request, "Document successfully uploaded!")
            return redirect(request.META.get('HTTP_REFERER', 'contract_dashboard'))
        else:
            messages.error(request, "Please correct the errors in the form.")
    else:
        form = ContractDocumentForm()

    try:
        clients = apps.get_model('clients', 'Client').objects.all()
        projects = apps.get_model('clients', 'Project').objects.all()
        # 🛡️ FIX: Updated to use status='ACTIVE' per the model's schema
        all_employees = apps.get_model('employees', 'Employee').objects.filter(status='ACTIVE')
    except LookupError:
        clients, projects, all_employees = [], [], []

    context = {
        'documents': all_docs, 'expiring_soon_count': expiring_soon_count, 'expired_count': expired_count,
        'active_count': active_count, 'form': form, 'can_edit': can_edit,
        'clients': clients, 'projects': projects, 'all_employees': all_employees,
        'f_client': f_client, 'f_project': f_project, 'f_sort': f_sort,
        'all_docs_raw': get_accessible_contracts(request.user, access_level)
    }
    return render(request, 'contracts/dashboard.html', context)

@login_required
def contract_journey_api(request, id):
    access_level = get_contracts_access_level(request.user)
    scoped_docs = get_accessible_contracts(request.user, access_level)
    doc = get_object_or_404(scoped_docs, id=id)

    journey = []
    current = doc
    while current:
        journey.append({
            'id': current.id, 'title': current.title, 'type': current.document_type.name,
            'number': current.document_number or 'No Ref',
            'start': current.start_date.strftime('%b %d, %Y') if current.start_date else 'N/A',
            'end': 'Perpetual' if current.is_perpetual else (current.end_date.strftime('%b %d, %Y') if current.end_date else 'N/A'),
            'status': current.status_data['label'], 'color': current.status_data['color'],
            'relation': 'Current Document' if current == doc else 'Previous Version (Replaced)',
            'url': current.file.url if current.file else '#'
        })
        current = current.previous_version

    parent = doc.parent_document
    while parent:
        journey.append({
            'id': parent.id, 'title': parent.title, 'type': parent.document_type.name,
            'number': parent.document_number or 'No Ref',
            'start': parent.start_date.strftime('%b %d, %Y') if parent.start_date else 'N/A',
            'end': 'Perpetual' if parent.is_perpetual else (parent.end_date.strftime('%b %d, %Y') if parent.end_date else 'N/A'),
            'status': parent.status_data['label'], 'color': parent.status_data['color'],
            'relation': 'Parent Agreement (Master)',
            'url': parent.file.url if parent.file else '#'
        })
        parent = parent.parent_document

    return JsonResponse({'journey': journey})

@login_required
def edit_contract(request, id):
    check_module_access(request, 'contracts', requires_edit=True)
    access_level = get_contracts_access_level(request.user)
    if access_level not in ['edit', 'full']: raise PermissionDenied("You require Edit/Full permissions to edit contracts.")

    scoped_docs = get_accessible_contracts(request.user, access_level)
    doc = get_object_or_404(scoped_docs, id=id)
    next_url = request.GET.get('next') or request.POST.get('next') or ''
    
    if request.method == 'POST':
        # Check if this is a single resource deletion command
        if request.POST.get('delete_allocation'):
            alloc_id = request.POST.get('allocation_id')
            ContractResource.objects.filter(id=alloc_id, contract=doc).delete()
            messages.success(request, "Resource allocation removed.")
            return redirect(request.META.get('HTTP_REFERER', 'edit_contract'))

        # Standard Edit Payload
        form = ContractDocumentForm(request.POST, request.FILES, instance=doc)
        if form.is_valid():
            updated_doc = form.save(commit=False)
            parent_id = request.POST.get('parent_document_id')
            if parent_id: updated_doc.parent_document_id = parent_id
            else: updated_doc.parent_document = None
            updated_doc.save()
            
            # Fire resource allocation parsing
            _process_contract_resources(request, updated_doc)
            
            messages.success(request, "Contract details successfully updated!")
            if next_url: return redirect(next_url)
            return redirect('contract_dashboard')
    else:
        form = ContractDocumentForm(instance=doc)
        
    all_docs_raw = get_accessible_contracts(request.user, access_level).exclude(id=doc.id)
    try: 
        # 🛡️ FIX: Updated to use status='ACTIVE'
        all_employees = apps.get_model('employees', 'Employee').objects.filter(status='ACTIVE')
    except LookupError: 
        all_employees = []
        
    return render(request, 'contracts/edit.html', {
        'form': form, 'doc': doc, 'next_url': next_url, 'all_docs_raw': all_docs_raw, 
        'all_employees': all_employees, 'active_resources': doc.resources.all()
    })

@login_required
def delete_contract(request, id):
    check_module_access(request, 'contracts', requires_edit=True)
    access_level = get_contracts_access_level(request.user)
    if access_level not in ['edit', 'full']: raise PermissionDenied("You require Edit/Full permissions to delete contracts.")

    scoped_docs = get_accessible_contracts(request.user, access_level)
    doc = get_object_or_404(scoped_docs, id=id)
    if request.method == 'POST':
        doc.delete()
        messages.success(request, "Contract deleted successfully.")
    return redirect(request.META.get('HTTP_REFERER', 'contract_dashboard'))

@login_required
def renew_contract(request, id):
    check_module_access(request, 'contracts', requires_edit=True)
    access_level = get_contracts_access_level(request.user)
    if access_level not in ['edit', 'full']: raise PermissionDenied("You require Edit/Full permissions to renew contracts.")

    scoped_docs = get_accessible_contracts(request.user, access_level)
    old_doc = get_object_or_404(scoped_docs, id=id)
    next_url = request.GET.get('next') or request.POST.get('next') or ''
    
    if request.method == 'POST':
        if request.POST.get('delete_allocation'):
            alloc_id = request.POST.get('allocation_id')
            ContractResource.objects.filter(id=alloc_id, contract=old_doc).delete()
            messages.success(request, "Resource allocation removed from the old contract.")
            return redirect(request.META.get('HTTP_REFERER', 'renew_contract'))

        form = ContractDocumentForm(request.POST, request.FILES)
        if form.is_valid():
            old_doc.end_date = now().date()
            old_doc.is_perpetual = False
            old_doc.save()
            
            new_doc = form.save(commit=False)
            new_doc.uploaded_by = request.user
            new_doc.previous_version = old_doc
            if old_doc.parent_document: new_doc.parent_document = old_doc.parent_document
            new_doc.save()
            
            # Fire manual new resource tags
            _process_contract_resources(request, new_doc)
            
            # Migrate the surviving active resources from old doc
            active_allocs = old_doc.resources.filter(end_date__isnull=True) | old_doc.resources.filter(end_date__gte=now().date())
            migrated_count = active_allocs.count()
            for alloc in active_allocs:
                alloc.contract = new_doc
                alloc.save()
            
            messages.success(request, f"Contract renewed! {migrated_count} active resources migrated. New tags applied.")
            if next_url: return redirect(next_url)
            return redirect('contract_dashboard')
    else:
        form = ContractDocumentForm(instance=old_doc)
        
    try: 
        # 🛡️ FIX: Updated to use status='ACTIVE'
        all_employees = apps.get_model('employees', 'Employee').objects.filter(status='ACTIVE')
    except LookupError: 
        all_employees = []
    
    return render(request, 'contracts/renew.html', {
        'form': form, 'old_doc': old_doc, 'next_url': next_url,
        'active_resources': old_doc.resources.all(), 'all_employees': all_employees
    })

@login_required
def export_contracts(request):
    check_module_access(request, 'contracts')
    access_level = get_contracts_access_level(request.user)
    if access_level not in ['edit', 'full']: raise PermissionDenied("You require Edit/Full permissions to export contracts.")

    wb = Workbook()
    ws = wb.active
    ws.title = "Contracts & Documents"
    
    headers = ["Doc No", "PO / Title", "Type", "Project Name", "Client Name", "Status", "Start Date", "End Date"]
    ws.append(headers)
    
    header_font = Font(bold=True)
    for col_num in range(1, len(headers) + 1):
        ws.cell(row=1, column=col_num).font = header_font

    scoped_docs = get_accessible_contracts(request.user, access_level)

    for doc in scoped_docs:
        ws.append([
            doc.document_number, doc.title, doc.document_type.name if doc.document_type else "",
            doc.project.project_name if getattr(doc, 'project', None) else "N/A",
            doc.client.company_name if getattr(doc, 'client', None) else "N/A",
            doc.status_data['label'], str(doc.start_date) if doc.start_date else "",
            "Perpetual" if doc.is_perpetual else str(doc.end_date) if doc.end_date else ""
        ])

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Contracts_Export.xlsx"'
    wb.save(response)
    return response