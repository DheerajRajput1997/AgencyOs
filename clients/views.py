# C:\Users\dharminder.singh\Documents\AgencyOS\clients\views.py

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.utils.timezone import now
from django.db.models import Q
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import Client, Project, ProjectAllocation, ClientPOC, CURRENCY_CHOICES
from employees.models import Employee
from .forms import ClientForm, ProjectForm, AllocationForm
from contracts.models import ContractDocument, DocumentType

# --- 🛡️ SECURITY HELPER: MATRIX RBAC ---
def get_clients_access_level(user):
    """Fetches the exact Matrix Permission level for the Clients Module."""
    if user.is_superuser:
        return 'full'
    try:
        from management.models import UserModulePermission
        perm = UserModulePermission.objects.get(user=user, module_name='clients')
        return perm.access_level
    except Exception:
        return 'none'

# --- CLIENTS ---
@login_required
def client_list(request):
    access_level = get_clients_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view the Clients module.")
        
    # 🛡️ SECURITY: RLS - If view only, PMs only see clients they have active projects with
    if access_level in ['edit', 'full']:
        clients = Client.objects.all().order_by('company_name')
    else:
        if hasattr(request.user, 'employee'):
            clients = Client.objects.filter(projects__internal_poc=request.user.employee).distinct().order_by('company_name')
        else:
            clients = Client.objects.none()
            
    return render(request, 'clients/client_list.html', {'clients': clients})

@login_required
def client_form(request, id=None):
    access_level = get_clients_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to modify client profiles.")

    if id:
        client = get_object_or_404(Client, id=id)
        title = "Edit Client"
    else:
        client = None
        title = "Add New Client"

    if request.method == 'POST':
        form = ClientForm(request.POST, instance=client)
        if form.is_valid():
            form.save()
            messages.success(request, "Client Saved Successfully!")
            return redirect('client_list')
        else:
            messages.error(request, "Unable to save. Please review the errors below.")
    else:
        form = ClientForm(instance=client)

    return render(request, 'clients/client_form.html', {'form': form, 'title': title})

# --- PROJECTS ---
@login_required
def project_list(request):
    access_level = get_clients_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view Projects.")

    # 🛡️ ROBUST RBAC Data Isolation
    if access_level in ['edit', 'full']:
        projects = Project.objects.all().order_by('-start_date')
    elif hasattr(request.user, 'employee'):
        # Standard PM: Only see projects where they are explicitly the internal_poc
        projects = Project.objects.filter(internal_poc=request.user.employee).order_by('-start_date')
    else:
        messages.warning(request, "System Alert: Your user account is not linked to an Employee Profile. Showing limited data.")
        projects = Project.objects.none()

    context = {
        'projects': projects,
        'active_count': projects.filter(status='ACTIVE').count(),
        'draft_count': projects.filter(status='DRAFT').count(),
    }
    return render(request, 'clients/project_list.html', context)

@login_required
def project_form(request, id=None):
    access_level = get_clients_access_level(request.user)
    if access_level not in ['edit', 'full']:
        raise PermissionDenied("You require Edit/Full permissions to modify projects.")

    if id:
        project = get_object_or_404(Project, id=id)
        title = f"Edit Project: {project.project_name}"
    else:
        project = None
        title = "Create New Project"

    if request.method == 'POST':
        form = ProjectForm(request.POST, request.FILES, instance=project)
        if form.is_valid():
            project = form.save()

            poc_names = request.POST.getlist('poc_name[]')
            poc_emails = request.POST.getlist('poc_email[]')
            project.client_pocs.all().delete()
            for name, email in zip(poc_names, poc_emails):
                if name.strip():
                    ClientPOC.objects.create(project=project, name=name.strip(), email=email.strip())

            # UPLOAD SOW 
            new_sow = None
            if 'sow_document' in request.FILES:
                doc_type = form.cleaned_data.get('master_document_type')
                if not doc_type:
                    doc_type, _ = DocumentType.objects.get_or_create(name="SOW")
                
                is_perpetual = form.cleaned_data.get('is_perpetual', False)
                new_sow = ContractDocument.objects.create(
                    client=project.client,
                    project=project,
                    document_type=doc_type,
                    document_number=project.sow_number or project.po_number or "N/A",
                    title=f"Master {doc_type.name} - {project.project_name}",
                    file=request.FILES['sow_document'],
                    start_date=project.start_date,
                    end_date=None if is_perpetual else project.end_date,
                    is_perpetual=is_perpetual,
                    uploaded_by=request.user
                )

            messages.success(request, "Project Core Details Saved! Navigate to the Dashboard to assign POs.")
            return redirect('project_detail', id=project.id)
        else:
            messages.error(request, "Failed to save project. Please correct the highlighted errors.")
    else:
        form = ProjectForm(instance=project)
        if project and not project.end_date:
            form.initial['is_perpetual'] = True

    return render(request, 'clients/project_form.html', {
        'form': form, 'title': title, 'all_employees': Employee.objects.filter(status='ACTIVE')
    })

@login_required
def project_detail(request, id):
    access_level = get_clients_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view Projects.")

    project = get_object_or_404(Project, id=id)
    
    # IDOR Security Check
    if access_level not in ['edit', 'full']:
        emp = getattr(request.user, 'employee', None)
        if not emp or project.internal_poc != emp:
             messages.error(request, "Security Alert: You are not authorized to view this project.")
             return redirect('project_list')

    can_edit = access_level in ['edit', 'full']

    allocations = project.allocations.select_related('employee', 'sow').all()
    all_employees = Employee.objects.filter(status='ACTIVE')
    all_doc_types = DocumentType.objects.all()
    
    all_contracts = ContractDocument.objects.filter(project=project).prefetch_related('project_allocations__employee').order_by('-uploaded_at')
    active_contracts = []
    old_contracts = []
    today = now().date()
    
    for c in all_contracts:
        if c.is_perpetual or (c.end_date and c.end_date >= today):
            active_contracts.append(c)
        else:
            old_contracts.append(c)
    
    if request.method == 'POST':
        if not can_edit:
            raise PermissionDenied("You require Edit/Full permissions to modify allocations.")

        if 'delete_allocation' in request.POST:
            alloc_id = request.POST.get('allocation_id')
            ProjectAllocation.objects.filter(id=alloc_id, project=project).delete()
            messages.success(request, "Resource allocation removed.")
            return redirect('project_detail', id=id)

        elif 'delete_contract' in request.POST:
            contract_id = request.POST.get('contract_id')
            ContractDocument.objects.filter(id=contract_id, project=project).delete()
            messages.success(request, "Contract Document deleted.")
            return redirect('project_detail', id=id)

        elif 'mega_allocate' in request.POST:
            doc_action = request.POST.get('doc_action')
            target_sow = None
            
            if doc_action == 'new' and request.FILES.get('new_sow_file'):
                sow_start = request.POST.get('sow_start_date') or project.start_date
                sow_perp = request.POST.get('sow_is_perpetual') == 'on'
                sow_end = None if sow_perp else request.POST.get('sow_end_date')
                
                type_id = request.POST.get('new_document_type')
                doc_type = DocumentType.objects.get(id=type_id) if type_id else DocumentType.objects.get_or_create(name="SOW")[0]
                
                target_sow = ContractDocument.objects.create(
                    client=project.client,
                    project=project,
                    document_type=doc_type,
                    document_number=request.POST.get('new_sow_number', 'N/A'),
                    title=request.POST.get('new_sow_title', f"SOW - {project.project_name}"),
                    file=request.FILES['new_sow_file'],
                    start_date=sow_start,
                    end_date=sow_end,
                    is_perpetual=sow_perp,
                    uploaded_by=request.user
                )
            elif doc_action == 'existing':
                doc_id = request.POST.get('existing_sow_id')
                if doc_id:
                    target_sow = ContractDocument.objects.get(id=doc_id)

            group_count = int(request.POST.get('resource_group_count', 1))
            success_count = 0
            
            for i in range(1, group_count + 1):
                emp_ids = request.POST.getlist(f'group_employees_{i}')
                rate = request.POST.get(f'group_rate_{i}') or 0.00
                
                fallback_start = target_sow.start_date if target_sow else project.start_date
                grp_start = request.POST.get(f'group_start_{i}') or fallback_start
                grp_perp = request.POST.get(f'group_perpetual_{i}') == 'on'
                grp_end = None if grp_perp else request.POST.get(f'group_end_{i}')
                
                for emp_id in emp_ids:
                    emp = Employee.objects.get(id=emp_id)
                    
                    overlaps = ProjectAllocation.objects.filter(project=project, employee=emp, active=True)
                    if grp_end:
                        overlaps = overlaps.filter(start_date__lte=grp_end).filter(Q(end_date__isnull=True) | Q(end_date__gte=grp_start))
                    else:
                        overlaps = overlaps.filter(Q(end_date__isnull=True) | Q(end_date__gte=grp_start))
                        
                    if overlaps.exists():
                        messages.warning(request, f"Blocked: {emp.first_name} {emp.last_name} already has an active allocation during these dates.")
                        continue
                        
                    ProjectAllocation.objects.create(
                        project=project, employee=emp, sow=target_sow,
                        bill_rate=rate, start_date=grp_start, end_date=grp_end, active=True
                    )
                    success_count += 1
            
            if success_count > 0:
                messages.success(request, f"Successfully created {success_count} new resource allocations!")
            return redirect('project_detail', id=id)

        else:
            form = AllocationForm(request.POST, project=project)
            if form.is_valid():
                alloc = form.save(commit=False)
                alloc.project = project
                alloc.save()
                messages.success(request, "Resource Allocated!")
                return redirect('project_detail', id=id)

    else:
        form = AllocationForm(project=project)

    return render(request, 'clients/project_detail.html', {
        'project': project,
        'allocations': allocations,
        'form': form,
        'active_contracts': active_contracts,
        'old_contracts': old_contracts,
        'all_contracts': all_contracts,
        'all_employees': all_employees,
        'all_doc_types': all_doc_types,
        'can_edit': can_edit
    })