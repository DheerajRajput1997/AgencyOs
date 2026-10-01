import json
import csv
from django.http import HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.text import slugify
from django.contrib.auth import get_user_model
from django.utils.timezone import now
from django.core.exceptions import PermissionDenied

from core.mixins import check_module_access
from clients.models import Client, Project 
from billing.models import BillingRule
from .models import Asset, AssetType, AssetFieldDefinition, AssetJourney, AssetAssignment

User = get_user_model()

# --- 🛡️ SECURITY HELPER: MATRIX-DRIVEN RBAC ---
def get_inventory_access_level(user):
    """
    Checks the UserModulePermission matrix for explicit 'inventory' access.
    Returns: 'none', 'view', 'edit', or 'full'
    """
    if user.is_superuser or user.is_staff:
        return 'full'
    try:
        from management.models import UserModulePermission
        perm = UserModulePermission.objects.get(user=user, module_name='inventory')
        return perm.access_level
    except Exception:
        return 'none'


@login_required
def asset_dashboard(request):
    check_module_access(request, 'inventory')
    
    # 🛡️ SECURITY: Strict Module Matrix Gatekeeping
    access_level = get_inventory_access_level(request.user)
    if access_level == 'none':
        raise PermissionDenied("You do not have authorization to view the Inventory Module.")
        
    can_edit = access_level in ['edit', 'full']
    
    assets = Asset.objects.select_related('asset_type').all().order_by('-created_at')
    asset_types = AssetType.objects.all()
    total_assets = Asset.objects.all()
    
    search_q = request.GET.get('q')
    status_filter = request.GET.get('status')
    type_filter = request.GET.get('type')
    
    if search_q:
        assets = assets.filter(asset_tag__icontains=search_q)
    if status_filter:
        assets = assets.filter(status=status_filter)
    if type_filter:
        assets = assets.filter(asset_type_id=type_filter)
        
    if 'export_csv' in request.GET:
        if not can_edit: 
            raise PermissionDenied("You require Edit/Full permissions to export database records.")
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="agencyos_inventory_report.csv"'
        writer = csv.writer(response)
        writer.writerow(['Asset Tag', 'Category', 'Status', 'Specifications', 'Date Added'])
        for asset in assets:
            spec_string = " | ".join([f"{k}: {v}" for k, v in asset.custom_attributes.items()])
            writer.writerow([asset.asset_tag, asset.asset_type.name, asset.get_status_display(), spec_string, asset.created_at.strftime("%d-%b-%Y")])
        return response

    return render(request, 'inventory/dashboard.html', {
        'assets': assets, 
        'asset_types': asset_types,
        'users': User.objects.all(),
        'clients': Client.objects.all(),
        'projects': Project.objects.all(),
        'billing_rules': BillingRule.objects.select_related('config__project').all(),
        'active_count': total_assets.filter(status='AVAILABLE').count(),
        'allocated_count': total_assets.filter(status='ALLOCATED').count(),
        'current_status': status_filter,
        'current_type': type_filter,
        'current_q': search_q,
        'status_choices': Asset.StatusChoices.choices,
        'can_edit': can_edit  # 🛡️ Injected for Frontend UI Hardening
    })


@login_required
def assign_asset(request, asset_id):
    check_module_access(request, 'inventory', requires_edit=True)
    if get_inventory_access_level(request.user) not in ['edit', 'full']:
        raise PermissionDenied("You require Edit permissions to assign assets.")
    
    asset = get_object_or_404(Asset, id=asset_id)
    
    if request.method == 'POST':
        assign_type = request.POST.get('assign_type')
        user_id = request.POST.get('assigned_user') if assign_type == 'employee' else None
        client_id = request.POST.get('assigned_client') if assign_type == 'client' else None
        
        project_id = request.POST.get('assigned_project')
        billing_rule_id = request.POST.get('billing_rule') 
        is_billable = request.POST.get('is_billable') == 'on'
        currency = request.POST.get('currency', 'USD')
        rate = request.POST.get('billing_rate') or 0
        
        AssetAssignment.objects.create(
            asset=asset, 
            assigned_user_id=user_id, 
            assigned_client_id=client_id,
            assigned_project_id=project_id, 
            billing_rule_id=billing_rule_id,
            is_billable=is_billable,
            currency=currency, 
            monthly_billing_rate=rate, 
            is_active=True
        )
        
        asset.status = 'ALLOCATED'
        asset.save()
        
        target = f"Client ID {client_id}" if assign_type == 'client' else f"Employee ID {user_id}"
        notes = f"Assigned to {target}. Billable: {is_billable} (Project ID: {project_id})"
        
        AssetJourney.objects.create(asset=asset, action='ASSIGNED', logged_by=request.user, notes=notes)
        messages.success(request, f"Asset {asset.asset_tag} assigned and linked to billing rules successfully.")
        return redirect('inventory:dashboard')


@login_required
def return_asset(request, asset_id):
    check_module_access(request, 'inventory', requires_edit=True)
    if get_inventory_access_level(request.user) not in ['edit', 'full']:
        raise PermissionDenied("You require Edit permissions to return assets.")
    
    asset = get_object_or_404(Asset, id=asset_id)
    
    if request.method == 'POST':
        condition = request.POST.get('return_condition', 'Good')
        location = request.POST.get('return_location', 'Main Office')
        notes = request.POST.get('return_notes', '')

        active_assignment = asset.assignments.filter(is_active=True).first()
        if active_assignment:
            active_assignment.is_active = False
            active_assignment.returned_date = now().date()
            active_assignment.condition_in = condition
            active_assignment.save()
            
        if condition in ['Faulty', 'Needs Repair', 'Broken']:
            asset.status = 'MAINTENANCE'
            action_type = 'REPORTED_FAULTY'
        else:
            asset.status = 'AVAILABLE'
            action_type = 'RETURNED_GOOD'
            
        asset.save()
        
        AssetJourney.objects.create(
            asset=asset, action=action_type, logged_by=request.user, 
            location=location, notes=f"Condition: {condition}. {notes}"
        )
        
        messages.info(request, f"Asset {asset.asset_tag} returned. Set to {asset.get_status_display()}.")
    return redirect('inventory:dashboard')


@login_required
def asset_journey(request, asset_id):
    check_module_access(request, 'inventory')
    if get_inventory_access_level(request.user) == 'none':
        raise PermissionDenied("You do not have authorization to view asset journeys.")
        
    asset = get_object_or_404(Asset, id=asset_id)
    logs = asset.journey_logs.all()
    assignments = asset.assignments.all().order_by('-assigned_date')
    return render(request, 'inventory/journey.html', {'asset': asset, 'logs': logs, 'assignments': assignments})


@login_required
def advanced_bulk_action(request):
    check_module_access(request, 'inventory', requires_edit=True)
    if get_inventory_access_level(request.user) not in ['edit', 'full']:
        raise PermissionDenied("You require Edit permissions to perform bulk operations.")
    
    if request.method == 'POST':
        action_type = request.POST.get('bulk_action_type') 
        tags_raw = request.POST.get('asset_tags', '')
        
        tags = [t.strip() for t in tags_raw.replace(',', '\n').split('\n') if t.strip()]
        assets = Asset.objects.filter(asset_tag__in=tags)
        
        if not assets.exists():
            messages.error(request, "No matching assets found from your pasted list.")
            return redirect('inventory:dashboard')

        count = 0
        if action_type == 'assign':
            c_id = request.POST.get('adv_assigned_client')
            p_id = request.POST.get('adv_assigned_project')
            billing_rule_id = request.POST.get('adv_billing_rule')
            is_billable = request.POST.get('adv_is_billable') == 'on'
            currency = request.POST.get('adv_currency', 'USD')
            rate = request.POST.get('adv_billing_rate') or 0

            for asset in assets.filter(status='AVAILABLE'):
                AssetAssignment.objects.create(
                    asset=asset, 
                    assigned_client_id=c_id, 
                    assigned_project_id=p_id, 
                    billing_rule_id=billing_rule_id,
                    is_billable=is_billable, 
                    currency=currency, 
                    monthly_billing_rate=rate, 
                    is_active=True
                )
                asset.status = 'ALLOCATED'
                asset.save()
                AssetJourney.objects.create(asset=asset, action='ASSIGNED', logged_by=request.user, notes=f"Bulk Assigned to Client ID {c_id}")
                count += 1
            messages.success(request, f"Successfully assigned {count} assets to Client/Project.")

        elif action_type == 'return':
            location = request.POST.get('adv_return_location', 'Main Office')
            for asset in assets.filter(status='ALLOCATED'):
                active = asset.assignments.filter(is_active=True).first()
                if active:
                    active.is_active = False
                    active.returned_date = now().date()
                    active.save()
                asset.status = 'AVAILABLE'
                asset.save()
                AssetJourney.objects.create(asset=asset, action='RETURNED_GOOD', location=location, logged_by=request.user, notes="Bulk Returned.")
                count += 1
            messages.success(request, f"Successfully returned {count} assets to {location}.")

    return redirect('inventory:dashboard')

@login_required
def bulk_asset_action(request):
    check_module_access(request, 'inventory', requires_edit=True)
    if get_inventory_access_level(request.user) not in ['edit', 'full']:
        raise PermissionDenied("You require Edit permissions to perform bulk operations.")
    
    if request.method == 'POST':
        action = request.POST.get('bulk_action')
        asset_ids = request.POST.getlist('selected_assets[]')
        if not asset_ids: return redirect('inventory:dashboard')
        assets = Asset.objects.filter(id__in=asset_ids)
        
        if action == 'mark_maintenance':
            assets.update(status='MAINTENANCE')
            for asset in assets: AssetJourney.objects.create(asset=asset, action='SENT_TO_REPAIR', logged_by=request.user)
            messages.warning(request, f"{assets.count()} assets moved to Maintenance.")
            
        elif action == 'mark_available':
            assets.update(status='AVAILABLE')
            for asset in assets: AssetJourney.objects.create(asset=asset, action='REPAIRED', logged_by=request.user)
            messages.success(request, f"{assets.count()} assets marked as Available.")
            
        elif action == 'mark_retired':
            assets.update(status='RETIRED')
            for asset in assets: AssetJourney.objects.create(asset=asset, action='RETIRED', logged_by=request.user, notes="Bulk Retired")
            messages.error(request, f"{assets.count()} assets permanently retired.")
            
    return redirect('inventory:dashboard')

@login_required
def delete_type(request, type_id):
    check_module_access(request, 'inventory', requires_edit=True)
    if get_inventory_access_level(request.user) not in ['edit', 'full']: raise PermissionDenied("Unauthorized.")
    
    asset_type = get_object_or_404(AssetType, id=type_id)
    if asset_type.asset_set.exists(): messages.error(request, "Cannot delete category containing assets.")
    else:
        asset_type.delete()
        messages.success(request, "Category deleted.")
    return redirect('inventory:dashboard')

@login_required
def setup_asset_type(request):
    check_module_access(request, 'inventory', requires_edit=True)
    if get_inventory_access_level(request.user) not in ['edit', 'full']: raise PermissionDenied("Unauthorized.")
    
    if request.method == 'POST':
        name, prefix = request.POST.get('type_name'), request.POST.get('type_prefix')
        new_type = AssetType.objects.create(name=name, prefix=prefix)
        process_field_submission(request, new_type)
        messages.success(request, f"Category '{name}' configured!")
        return redirect('inventory:dashboard')
    return render(request, 'inventory/setup_type.html', {'field_types': AssetFieldDefinition.FieldTypeChoices.choices})

@login_required
def edit_asset_type(request, type_id):
    check_module_access(request, 'inventory', requires_edit=True)
    if get_inventory_access_level(request.user) not in ['edit', 'full']: raise PermissionDenied("Unauthorized.")
    
    asset_type = get_object_or_404(AssetType, id=type_id)
    if request.method == 'POST':
        asset_type.name, asset_type.prefix = request.POST.get('type_name'), request.POST.get('type_prefix')
        asset_type.save()
        process_field_submission(request, asset_type)
        messages.success(request, f"Category '{asset_type.name}' updated!")
        return redirect('inventory:dashboard')
    return render(request, 'inventory/setup_type.html', {'asset_type': asset_type, 'fields': asset_type.custom_fields.all(), 'field_types': AssetFieldDefinition.FieldTypeChoices.choices})

def process_field_submission(request, asset_type):
    col_ids, col_names = request.POST.getlist('col_id[]'), request.POST.getlist('col_name[]')
    col_types, col_choices = request.POST.getlist('col_type[]'), request.POST.getlist('col_choices[]') 
    col_defaults, col_parents = request.POST.getlist('col_default[]'), request.POST.getlist('col_parent[]')

    processed_ids = []
    for i in range(len(col_names)):
        name = col_names[i].strip()
        if not name: continue
        c_id, config = col_ids[i] if i < len(col_ids) else "", col_choices[i]

        if col_types[i] == 'DEPENDENT_DROPDOWN':
            try: config = json.dumps(json.loads(config))
            except: config = "{}"

        field = AssetFieldDefinition.objects.get(id=c_id, asset_type=asset_type) if c_id else AssetFieldDefinition(asset_type=asset_type, field_key=slugify(name))
        field.field_name, field.field_type, field.choices_configuration = name, col_types[i], config
        field.default_value, field.order = col_defaults[i], i
        field.save()
        processed_ids.append(field.id)

    for i in range(len(col_names)):
        if col_types[i] == 'DEPENDENT_DROPDOWN' and col_parents[i]:
            field = AssetFieldDefinition.objects.get(asset_type=asset_type, field_name=col_names[i])
            field.parent_field = AssetFieldDefinition.objects.filter(asset_type=asset_type, field_name=col_parents[i]).first()
            field.save()

    asset_type.custom_fields.exclude(id__in=processed_ids).delete()

@login_required
def add_dynamic_asset(request, type_id):
    check_module_access(request, 'inventory', requires_edit=True)
    if get_inventory_access_level(request.user) not in ['edit', 'full']: raise PermissionDenied("Unauthorized.")
    
    asset_type = get_object_or_404(AssetType, id=type_id)
    fields = asset_type.custom_fields.all().order_by('order')

    if request.method == 'POST':
        custom_data = {}
        for field in fields:
            val = request.POST.get(field.field_key)
            if not val and field.default_value: val = field.default_value
            custom_data[field.field_key] = (val == 'on') if field.field_type == 'BOOLEAN' else val
        Asset.objects.create(asset_type=asset_type, asset_tag=request.POST.get('asset_tag', '').strip() or None, custom_attributes=custom_data)
        messages.success(request, "Asset registered!")
        return redirect('inventory:dashboard')
    return render(request, 'inventory/add_asset.html', {'asset_type': asset_type, 'fields': fields})