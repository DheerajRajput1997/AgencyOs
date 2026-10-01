# C:\Users\dharminder.singh\Documents\AgencyOS\inventory\admin.py

from django.contrib import admin
from django.db import models
from django.forms import Textarea
from .models import AssetType, AssetFieldDefinition, Asset

class AssetFieldDefinitionInline(admin.StackedInline):
    """
    StackedInline gives the JSON configuration and default value boxes 
    plenty of room to breathe on the screen.
    """
    model = AssetFieldDefinition
    extra = 1
    prepopulated_fields = {'field_key': ('field_name',)}
    
    # UI cleanup for textareas
    formfield_overrides = {
        models.TextField: {'widget': Textarea(attrs={'rows': 3, 'cols': 60})},
    }
    
    fieldsets = (
        ('Basic Field Setup', {
            'fields': (('field_name', 'field_key'), ('field_type', 'is_required', 'order'), 'default_value')
        }),
        ('Dropdown & Logic Configuration', {
            'fields': ('parent_field', 'choices_configuration'),
            'description': "Only use these if selecting Dropdown or Dependent types."
        }),
    )

@admin.register(AssetType)
class AssetTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'prefix', 'created_at')
    inlines = [AssetFieldDefinitionInline]
    search_fields = ('name',)

@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    # 🛡️ FIXED: Removed 'purchase_cost' from list_display as it is now dynamic
    list_display = ('asset_tag', 'asset_type', 'status', 'created_at')
    list_filter = ('status', 'asset_type')
    search_fields = ('asset_tag',)
    readonly_fields = ('created_at', 'updated_at')