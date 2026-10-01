from django.contrib import admin
from .models import Client, Project, ProjectAllocation

# 1. Resource Allocation Inline (Shown inside Project)
class ProjectAllocationInline(admin.TabularInline):
    model = ProjectAllocation
    extra = 1
    autocomplete_fields = ['employee'] # Searchable dropdown for employees

# 2. Client Admin
@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ('company_name', 'contact_person_name', 'contact_email', 'default_currency')
    search_fields = ('company_name', 'contact_person_name')
    list_filter = ('default_currency',)

# 3. Project Admin
@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('project_name', 'client', 'sow_number', 'status', 'billing_type')
    list_filter = ('status', 'billing_type')
    search_fields = ('project_name', 'sow_number', 'client__company_name')
    
    # This shows the "Add Resource" table inside the Project screen
    inlines = [ProjectAllocationInline] 

# 4. Allocation Master List (Optional view for all allocations)
@admin.register(ProjectAllocation)
class AllocationAdmin(admin.ModelAdmin):
    list_display = ('employee', 'project', 'bill_rate', 'start_date', 'active')
    list_filter = ('active', 'project')
    search_fields = ('employee__first_name', 'project__project_name')