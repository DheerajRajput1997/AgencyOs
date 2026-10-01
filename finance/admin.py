from django.contrib import admin
from .models import ExpenseClaim, ExpenseItem, ExpenseCategory

class ExpenseItemInline(admin.TabularInline):
    model = ExpenseItem
    extra = 1

@admin.register(ExpenseClaim)
class ExpenseClaimAdmin(admin.ModelAdmin):
    list_display = ('title', 'employee', 'status', 'get_total', 'created_at')
    list_filter = ('status', 'created_at')
    inlines = [ExpenseItemInline]

    def get_total(self, obj):
        return obj.total_amount
    get_total.short_description = 'Total Amount'

@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'max_limit')