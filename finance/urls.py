from django.urls import path
from . import views

app_name = 'finance'

urlpatterns = [
    # Employee Views
    path('', views.expense_list, name='list'),
    path('add/', views.create_expense, name='create'),
    path('<int:pk>/', views.expense_detail, name='detail'),
    path('<int:pk>/edit/', views.expense_edit, name='edit'),
    path('<int:pk>/delete/', views.expense_delete, name='delete'),

    # Manager/Admin Approval Views
    path('approvals/', views.approval_list, name='approval_list'),
    path('<int:pk>/approve/', views.approve_expense, name='approve'),
    path('<int:pk>/reject/', views.reject_expense, name='reject'),
]