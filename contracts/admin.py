from django.contrib import admin
from .models import DocumentType, ContractDocument

@admin.register(DocumentType)
class DocumentTypeAdmin(admin.ModelAdmin):
    list_display = ('name',)
    search_fields = ('name',)

@admin.register(ContractDocument)
class ContractDocumentAdmin(admin.ModelAdmin):
    list_display = ('title', 'document_number', 'document_type', 'client', 'start_date', 'end_date', 'is_perpetual')
    list_filter = ('document_type', 'is_perpetual')
    search_fields = ('title', 'document_number', 'client__client_name', 'project__project_name')