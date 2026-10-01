# C:\Users\dharminder.singh\Documents\AgencyOS\attendance\views.py

import csv
import datetime
import io
import os
from decimal import Decimal
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.utils.timezone import now
from django.http import HttpResponse, Http404, FileResponse
from django.db.models import Q, Sum
from django.core.exceptions import ValidationError, PermissionDenied 
from django.apps import apps
from django.conf import settings as django_settings

# EXCEL AND PDF IMPORTS
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

from .models import DailyAttendance, LeaveBalance, LeaveType, LeaveRequest, TimesheetEntry, AttendanceSettings, UploadedTimesheet
from employees.models import Employee
from .forms import AdminLeaveRequestForm, TimesheetUploadForm
from .utils import get_manageable_employees, has_attendance_admin_perm
from core.mixins import check_module_access

def has_custom_perm(user, perm_name):
    if user.is_superuser: return True
    try:
        UserModulePermission = apps.get_model('management', 'UserModulePermission')
        perm = UserModulePermission.objects.get(user=user, module_name=perm_name)
        return perm.access_level in ['view', 'edit', 'full']
    except LookupError:
        return False
    except UserModulePermission.DoesNotExist:
        return False

# --- 1. MY PERSONAL WORKSPACE ---
@login_required
def attendance_dashboard(request):
    check_module_access(request, 'attendance')
    
    try:
        employee = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        messages.error(request, "Employee profile not found. Please contact HR.")
        return redirect('home')

    today = now().date()
    today_attendance, _ = DailyAttendance.objects.get_or_create(employee=employee, date=today)
    timesheet_error = None
    settings, _ = AttendanceSettings.objects.get_or_create(employee=employee)
    
    show_timesheet_widget = settings.is_timesheet_mandatory
    show_clock_widget = settings.is_clockin_mandatory
    show_upload_widget = settings.is_upload_mandatory

    try:
        ProjectAllocation = apps.get_model('clients', 'ProjectAllocation')
        Project = apps.get_model('clients', 'Project')
    except LookupError:
        ProjectAllocation = None
        Project = None

    if request.method == 'POST':
        if 'clock_action' in request.POST:
            if not show_clock_widget: raise PermissionDenied("Security Block: Clock In actions disabled.")
            action = request.POST.get('clock_action')
            if action == 'in' and not today_attendance.clock_in:
                today_attendance.clock_in = now()
                today_attendance.save()
                messages.success(request, "Clocked IN successfully!")
            elif action == 'out' and not today_attendance.clock_out:
                today_attendance.clock_out = now()
                today_attendance.save()
                messages.success(request, "Clocked OUT successfully!")
            return redirect(request.META.get('HTTP_REFERER', 'attendance_dashboard'))

        if 'apply_leave' in request.POST:
            try:
                l_type = LeaveType.objects.get(id=request.POST.get('leave_type_id'))
                LeaveRequest.objects.create(
                    employee=employee, leave_type=l_type, start_date=request.POST.get('start_date'),
                    end_date=request.POST.get('end_date'), reason=request.POST.get('reason'), 
                    status='PENDING', requested_by=request.user
                )
                messages.success(request, "Leave Request Submitted!")
            except Exception as e:
                messages.error(request, f"Error: {str(e)}")
            return redirect(request.META.get('HTTP_REFERER', 'attendance_dashboard'))
            
        if 'submit_timesheet' in request.POST:
            if not show_timesheet_widget: raise PermissionDenied("Security Block: Timesheet submissions disabled.")
            try:
                if ProjectAllocation:
                    allocation = ProjectAllocation.objects.filter(project__id=request.POST.get('project_id'), employee=employee, active=True).first()
                    if allocation:
                        entry = TimesheetEntry(
                            employee=employee, project=allocation.project, date=request.POST.get('date'),
                            start_time=request.POST.get('start_time') or None, end_time=request.POST.get('end_time') or None, 
                            hours_worked=request.POST.get('hours'), task_description=request.POST.get('task'), status='SUBMITTED'
                        )
                        entry.full_clean() 
                        entry.save()
                        messages.success(request, "Timesheet Logged!")
                        return redirect(request.META.get('HTTP_REFERER', 'attendance_dashboard'))
                    else:
                        timesheet_error = "Active project allocation not found."
                else:
                    timesheet_error = "Project module not found."
            except ValidationError as e:
                if hasattr(e, 'messages'): timesheet_error = " ".join(e.messages)
                else: timesheet_error = "Validation failed."
            except Exception:
                timesheet_error = "Please ensure all fields are correct."
                
        if 'upload_timesheet' in request.POST:
            if not show_upload_widget: raise PermissionDenied("Security Block: Timesheet uploads disabled.")
            upload_form = TimesheetUploadForm(request.POST, request.FILES)
            if upload_form.is_valid():
                upload = upload_form.save(commit=False)
                upload.employee = employee
                # Validate File Size (Max 5MB)
                if upload.file.size > 5 * 1024 * 1024:
                    messages.error(request, "File size exceeds 5MB limit.")
                else:
                    upload.save()
                    messages.success(request, "Timesheet file uploaded successfully!")
            else:
                messages.error(request, "Invalid file format or missing dates.")
            return redirect(request.META.get('HTTP_REFERER', 'attendance_dashboard'))

    leave_balances = LeaveBalance.objects.filter(employee=employee)
    leave_history = LeaveRequest.objects.filter(employee=employee).order_by('-created_at')[:5]
    recent_timesheets = TimesheetEntry.objects.filter(employee=employee).order_by('-created_at')[:5]
    recent_uploads = UploadedTimesheet.objects.filter(employee=employee).order_by('-created_at')[:5]
    
    last_entry_today = TimesheetEntry.objects.filter(employee=employee, date=today).order_by('-created_at').first()
    last_project_id = last_entry_today.project_id if last_entry_today else None
    last_end_time = last_entry_today.end_time.strftime('%H:%M') if (last_entry_today and last_entry_today.end_time) else ''

    is_true_manager = Employee.objects.filter(manager=employee).exists()
    has_active_delegations = LeaveRequest.objects.filter(delegated_to=request.user, status='PENDING').exists() or \
                             TimesheetEntry.objects.filter(delegated_to=request.user, status='SUBMITTED').exists() or \
                             UploadedTimesheet.objects.filter(delegated_to=request.user, status='PENDING').exists()
    
    projects = []
    if Project:
        projects = Project.objects.filter(allocations__employee=employee, allocations__active=True).distinct()

    upload_form = TimesheetUploadForm()

    context = {
        'employee': employee, 'today_attendance': today_attendance, 'leave_balances': leave_balances,
        'leave_history': leave_history, 'leave_types': LeaveType.objects.all(), 'recent_timesheets': recent_timesheets,
        'recent_uploads': recent_uploads, 'last_project_id': last_project_id, 'last_end_time': last_end_time,
        'is_manager': is_true_manager or has_active_delegations, 
        'is_admin_team': has_attendance_admin_perm(request.user),
        'projects': projects, 'timesheet_error': timesheet_error,
        'show_timesheet_widget': show_timesheet_widget, 'show_clock_widget': show_clock_widget,
        'show_upload_widget': show_upload_widget, 'upload_form': upload_form
    }
    return render(request, 'attendance/dashboard.html', context)


# --- 2. HIERARCHICAL MARK LEAVE ---
@login_required
def mark_leave(request):
    check_module_access(request, 'attendance', requires_edit=True)
    manageable = get_manageable_employees(request.user)
    if not manageable.exists():
        messages.error(request, "Access Denied.")
        return redirect('attendance_dashboard')

    if request.method == 'POST':
        form = AdminLeaveRequestForm(request.POST, user=request.user)
        if form.is_valid():
            leave = form.save(commit=False)
            leave.requested_by = request.user
            if hasattr(leave, 'entered_by'): leave.entered_by = request.user
            is_hr = has_attendance_admin_perm(request.user)
            is_manager_of_target = False
            try:
                if leave.employee.manager == request.user.employee: is_manager_of_target = True
            except: pass
            if is_hr or is_manager_of_target:
                leave.status = 'APPROVED'
                leave.approved_by = request.user
                leave.approval_date = now()
            leave.save()
            messages.success(request, f"Leave entry recorded for {leave.employee.first_name}")
            return redirect(request.META.get('HTTP_REFERER', 'attendance_dashboard'))
    else:
        form = AdminLeaveRequestForm(user=request.user)
    return render(request, 'attendance/mark_leave.html', {'form': form})


# --- 3. MANAGER CONSOLE (REVAMPED BULK & DELEGATION) ---
@login_required
def manager_dashboard(request):
    check_module_access(request, 'attendance')
    try:
        manager = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return redirect('attendance_dashboard')

    subordinates = get_manageable_employees(request.user).exclude(id=manager.id)
    has_subordinates = subordinates.exists() or request.user.is_superuser
    has_delegations = LeaveRequest.objects.filter(delegated_to=request.user, status='PENDING').exists() or \
                      TimesheetEntry.objects.filter(delegated_to=request.user, status='SUBMITTED').exists() or \
                      UploadedTimesheet.objects.filter(delegated_to=request.user, status='PENDING').exists()

    if not (has_subordinates or has_delegations):
        messages.error(request, "Access Denied. You have no active team approvals or delegated tasks.")
        return redirect('attendance_dashboard')

    rbac_filter = Q(employee__in=subordinates) | Q(delegated_to=request.user)

    if request.method == 'POST':
        if 'bulk_action' in request.POST:
            action_type = request.POST.get('action_type') # 'leave', 'timesheet', 'upload'
            decision = request.POST.get('bulk_decision') # 'approve', 'reject', 'delegate'
            item_ids = request.POST.getlist('item_ids')
            comment = request.POST.get('manager_comment', '')
            delegate_user_id = request.POST.get('delegate_user_id')

            if not item_ids:
                messages.warning(request, "No items were selected.")
                return redirect(request.META.get('HTTP_REFERER', 'manager_dashboard'))

            if action_type == 'leave':
                qs = LeaveRequest.objects.filter(id__in=item_ids, status='PENDING').filter(rbac_filter)
                count = qs.count()
                if decision == 'approve':
                    qs.update(status='APPROVED', approved_by=request.user, approval_date=now())
                    messages.success(request, f"{count} Leave(s) Approved.")
                elif decision == 'reject':
                    qs.update(status='REJECTED', approved_by=request.user, approval_date=now(), manager_comment=comment)
                    messages.success(request, f"{count} Leave(s) Rejected.")
                elif decision == 'delegate' and delegate_user_id:
                    qs.update(delegated_to_id=delegate_user_id)
                    messages.success(request, f"{count} Leave(s) transferred.")

            elif action_type == 'timesheet':
                qs = TimesheetEntry.objects.filter(id__in=item_ids, status='SUBMITTED').filter(rbac_filter)
                count = qs.count()
                if decision == 'approve':
                    qs.update(status='APPROVED', is_locked=True)
                    messages.success(request, f"{count} Timesheet(s) Approved.")
                elif decision == 'reject':
                    qs.update(status='REJECTED', is_locked=False, manager_comment=comment)
                    messages.success(request, f"{count} Timesheet(s) Rejected.")
                elif decision == 'delegate' and delegate_user_id:
                    qs.update(delegated_to_id=delegate_user_id)
                    messages.success(request, f"{count} Timesheet(s) transferred.")
                    
            elif action_type == 'upload':
                qs = UploadedTimesheet.objects.filter(id__in=item_ids, status='PENDING').filter(rbac_filter)
                count = qs.count()
                if decision == 'approve':
                    qs.update(status='APPROVED', approved_by=request.user, approval_date=now())
                    messages.success(request, f"{count} Uploaded File(s) Approved.")
                elif decision == 'reject':
                    qs.update(status='REJECTED', approved_by=request.user, approval_date=now(), manager_comment=comment)
                    messages.success(request, f"{count} Uploaded File(s) Rejected.")
                elif decision == 'delegate' and delegate_user_id:
                    qs.update(delegated_to_id=delegate_user_id)
                    messages.success(request, f"{count} Upload(s) transferred.")
            
            return redirect(request.META.get('HTTP_REFERER', 'manager_dashboard'))

        if 'export_report' in request.POST or 'view_print' in request.POST:
            # Report Logic Remains Unchanged
            report_type = request.POST.get('report_type')
            target_employee_id = request.POST.get('employee_id')
            if target_employee_id:
                target_users = subordinates.filter(id=target_employee_id)
                filter_name = f"{target_users.first().first_name}_Report"
            else:
                target_users = subordinates
                filter_name = "Team_Report"

            if report_type == 'timesheets':
                headers = ['Date', 'Employee', 'Project', 'Task', 'Hours', 'Status']
                data = TimesheetEntry.objects.filter(employee__in=target_users).order_by('-date')
            elif report_type == 'attendance':
                headers = ['Date', 'Employee', 'Clock In', 'Clock Out', 'Status']
                data = DailyAttendance.objects.filter(employee__in=target_users).order_by('-date')

            if 'view_print' in request.POST:
                return render(request, 'attendance/report_print.html', {
                    'report_type': report_type, 'manager': manager, 'date': now().date(),
                    'data': data, 'headers': headers, 'filter_name': filter_name
                })
            elif 'export_report' in request.POST:
                response = HttpResponse(content_type='text/csv')
                response['Content-Disposition'] = f'attachment; filename="{filter_name}.csv"'
                writer = csv.writer(response)
                writer.writerow(headers)
                for row in data:
                    if report_type == 'timesheets':
                        writer.writerow([row.date, f"{row.employee.first_name} {row.employee.last_name}", row.project.project_name, row.task_description, row.hours_worked, row.status])
                    elif report_type == 'attendance':
                        c_in = row.clock_in.strftime('%H:%M') if row.clock_in else '-'
                        c_out = row.clock_out.strftime('%H:%M') if row.clock_out else '-'
                        writer.writerow([row.date, f"{row.employee.first_name} {row.employee.last_name}", c_in, c_out, 'Present' if row.is_present else 'Absent'])
                return response

    # GET Request: Generate filtered Lists
    f_emp = request.GET.get('f_emp')
    f_start = request.GET.get('f_start')
    f_end = request.GET.get('f_end')

    leaves_qs = LeaveRequest.objects.filter(rbac_filter, status='PENDING')
    timesheets_qs = TimesheetEntry.objects.filter(rbac_filter, status='SUBMITTED')
    uploads_qs = UploadedTimesheet.objects.filter(rbac_filter, status='PENDING')

    if f_emp:
        leaves_qs = leaves_qs.filter(employee_id=f_emp)
        timesheets_qs = timesheets_qs.filter(employee_id=f_emp)
        uploads_qs = uploads_qs.filter(employee_id=f_emp)
    if f_start:
        leaves_qs = leaves_qs.filter(start_date__gte=f_start)
        timesheets_qs = timesheets_qs.filter(date__gte=f_start)
        uploads_qs = uploads_qs.filter(period_start__gte=f_start)
    if f_end:
        leaves_qs = leaves_qs.filter(end_date__lte=f_end)
        timesheets_qs = timesheets_qs.filter(date__lte=f_end)
        uploads_qs = uploads_qs.filter(period_end__lte=f_end)

    pending_leaves = leaves_qs.order_by('start_date')
    pending_timesheets = timesheets_qs.order_by('-date')
    pending_uploads = uploads_qs.order_by('-created_at')

    valid_emp_ids = set(list(leaves_qs.values_list('employee_id', flat=True)) + 
                        list(timesheets_qs.values_list('employee_id', flat=True)) +
                        list(uploads_qs.values_list('employee_id', flat=True)))
    filter_employees = Employee.objects.filter(id__in=valid_emp_ids).distinct()
    all_active_users = User.objects.filter(is_active=True).exclude(id=request.user.id).order_by('first_name')

    return render(request, 'attendance/manager_dashboard.html', {
        'pending_leaves': pending_leaves, 
        'pending_timesheets': pending_timesheets,
        'pending_uploads': pending_uploads,
        'filter_employees': filter_employees,
        'all_active_users': all_active_users,
        'f_emp': f_emp, 'f_start': f_start, 'f_end': f_end
    })

# --- DOWNLOAD SECURE FILE ---
@login_required
def download_timesheet_file(request, file_id):
    upload = get_object_or_404(UploadedTimesheet, id=file_id)
    
    # RBAC: Only the uploader, their manager, or delegated reviewer can download it
    subordinates = get_manageable_employees(request.user)
    if upload.employee.user != request.user and upload.employee not in subordinates and upload.delegated_to != request.user and not request.user.is_superuser:
        raise PermissionDenied("You do not have permission to view this file.")
        
    file_path = upload.file.path
    if os.path.exists(file_path):
        response = FileResponse(open(file_path, 'rb'), as_attachment=True, filename=upload.filename())
        return response
    raise Http404("File not found on server.")


# --- 4. EXPORT MY TIMESHEET ENGINE ---
@login_required
def export_my_timesheet(request):
    if request.method == 'POST':
        try:
            employee = Employee.objects.get(user=request.user)
        except Employee.DoesNotExist:
            return HttpResponse("Employee profile not found.", status=404)

        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        project_id = request.POST.get('project_id')
        status = request.POST.get('status')
        export_format = request.POST.get('format', 'excel')

        qs = TimesheetEntry.objects.filter(employee=employee).order_by('date')

        if start_date and end_date:
            qs = qs.filter(date__range=[start_date, end_date])
        if project_id and project_id != 'ALL':
            qs = qs.filter(project_id=project_id)
        if status and status != 'ALL':
            qs = qs.filter(status=status)

        total_hours = qs.aggregate(total=Sum('hours_worked'))['total'] or Decimal('0.00')
        approver_name = f"{employee.manager.first_name} {employee.manager.last_name}" if employee.manager else "No Manager Assigned"
        proj_name = qs.first().project.project_name if (project_id and project_id != 'ALL' and qs.exists()) else "All Projects"
        file_name = f"Timesheet_{employee.employee_id}_{now().strftime('%Y%m%d')}"

        if export_format == 'excel':
            wb = Workbook()
            ws = wb.active
            ws.title = "Timesheet Export"
            ws.append(["Employee Name:", f"{employee.first_name} {employee.last_name}", "", "Approver:", approver_name])
            ws.append(["Employee Code:", employee.employee_id, "", "Project:", proj_name])
            ws.append(["Date Range:", f"{start_date or 'Start'} to {end_date or 'Present'}", "", "Filter Status:", status or "ALL"])
            ws.append([]) 
            headers = ["Date", "Project", "Task Description", "Start Time", "End Time", "Hours", "Status"]
            ws.append(headers)
            for entry in qs:
                ws.append([
                    entry.date.strftime('%Y-%m-%d'), entry.project.project_name, entry.task_description,
                    entry.start_time.strftime('%H:%M') if entry.start_time else '-',
                    entry.end_time.strftime('%H:%M') if entry.end_time else '-', float(entry.hours_worked), entry.get_status_display()
                ])
            ws.append([])
            ws.append(["", "", "", "", "TOTAL HOURS:", float(total_hours), ""])
            response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            response['Content-Disposition'] = f'attachment; filename="{file_name}.xlsx"'
            wb.save(response)
            return response

        elif export_format == 'pdf':
            response = HttpResponse(content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="{file_name}.pdf"'
            doc = SimpleDocTemplate(response, pagesize=landscape(letter))
            elements = []
            styles = getSampleStyleSheet()
            elements.append(Paragraph(f"<b>Timesheet Report</b>", styles['Title']))
            elements.append(Spacer(1, 12))
            header_data = [
                [Paragraph(f"<b>Employee:</b> {employee.first_name} {employee.last_name}"), Paragraph(f"<b>Approver:</b> {approver_name}")],
                [Paragraph(f"<b>Emp Code:</b> {employee.employee_id}"), Paragraph(f"<b>Project:</b> {proj_name}")],
                [Paragraph(f"<b>Date Range:</b> {start_date or 'Start'} to {end_date or 'Present'}"), Paragraph(f"<b>Filter Status:</b> {status or 'ALL'}")]
            ]
            header_table = Table(header_data, colWidths=[350, 350])
            elements.append(header_table)
            elements.append(Spacer(1, 20))
            table_data = [["Date", "Project", "Task", "In", "Out", "Hours", "Status"]]
            for entry in qs:
                table_data.append([
                    entry.date.strftime('%Y-%m-%d'), Paragraph(entry.project.project_name, styles['Normal']),
                    Paragraph(entry.task_description[:50] + "..." if len(entry.task_description) > 50 else entry.task_description, styles['Normal']),
                    entry.start_time.strftime('%H:%M') if entry.start_time else '-', entry.end_time.strftime('%H:%M') if entry.end_time else '-',
                    str(entry.hours_worked), entry.get_status_display()
                ])
            table_data.append(["", "", "", "", "TOTAL:", str(total_hours), ""])
            t = Table(table_data, colWidths=[70, 100, 300, 50, 50, 50, 80])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#072942")),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#E8F0F2")),
                ('GRID', (0, 0), (-1, -2), 1, colors.lightgrey),
                ('LINEABOVE', (0, -1), (-1, -1), 2, colors.black), 
                ('FONTNAME', (4, -1), (5, -1), 'Helvetica-Bold'), 
            ]))
            elements.append(t)
            doc.build(elements)
            return response

    return redirect('attendance_dashboard')