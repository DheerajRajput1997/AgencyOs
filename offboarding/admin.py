from django.contrib import admin
from .models import Resignation, ExitTask

class ExitTaskInline(admin.TabularInline):
    model = ExitTask
    extra = 1

@admin.register(Resignation)
class ResignationAdmin(admin.ModelAdmin):
    list_display = ('employee', 'status', 'requested_last_day', 'approved_last_day')
    list_filter = ('status',)
    inlines = [ExitTaskInline]
    
    fieldsets = (
        ('Resignation Details', {'fields': ('employee', 'reason', 'notice_period_start')}),
        ('Exit Planning', {'fields': (('requested_last_day', 'approved_last_day'), 'status')}),
        ('HR Section', {'fields': ('exit_interview_notes',)}),
    )