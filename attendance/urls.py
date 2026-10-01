# C:\Users\dharminder.singh\Documents\AgencyOS\attendance\urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('', views.attendance_dashboard, name='attendance_dashboard'),
    path('team/', views.manager_dashboard, name='manager_dashboard'),
    path('mark-leave/', views.mark_leave, name='mark_leave'),
    path('export-timesheet/', views.export_my_timesheet, name='export_my_timesheet'),
    
    # NEW: Secure File Download Route
    path('download-timesheet/<int:file_id>/', views.download_timesheet_file, name='download_timesheet_file'),
]