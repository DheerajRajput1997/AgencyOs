# C:\Users\dharminder.singh\Documents\AgencyOS\payroll\services.py

import datetime
import calendar
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.db.models import Sum
from .models import PayrollRun, PayStatement, MonthlyVariable, VendorReconciliation, TenantPayrollConfiguration
from attendance.models import TimesheetEntry, LeaveRequest, LeaveBalance
from employees.models import Employee

def safe_decimal(val, default='0.00'):
    """Guarantees a safe Decimal return, preventing TypeError or InvalidOperation crashes."""
    if val is None: return Decimal(default)
    try: return Decimal(str(val))
    except (InvalidOperation, TypeError, ValueError): return Decimal(default)

@transaction.atomic
def generate_draft_payroll(year, month, generated_by_user=None):
    start_date = datetime.date(year, month, 1)
    _, num_days_in_month = calendar.monthrange(year, month)
    end_date = datetime.date(year, month, num_days_in_month)

    # 1. Fetch Global Settings
    payroll_run, created = PayrollRun.objects.get_or_create(
        run_month=start_date, defaults={'status': 'DRAFT', 'generated_by': generated_by_user}
    )
    if payroll_run.status == 'PROCESSED':
        raise ValueError("Cannot recalculate a locked payroll.")

    payroll_run.statements.all().delete()
    payroll_run.vendor_recons.all().delete()
    
    config, _ = TenantPayrollConfiguration.objects.get_or_create(id=1)

    active_employees = Employee.objects.filter(status='ACTIVE', compensation_profile__isnull=False)
    vendor_hours_tracker = {}

    for employee in active_employees:
        profile = employee.compensation_profile
        variables = MonthlyVariable.objects.filter(employee=employee, run_month=start_date).first()
        
        var_additions = safe_decimal(variables.total_variable_additions()) if variables else Decimal('0.00')
        var_deductions = safe_decimal(variables.total_variable_deductions()) if variables else Decimal('0.00')

        earnings_json = {}
        deductions_json = {}

        if profile.pay_basis == 'MONTHLY':
            
            # --- THE LEAVE EXHAUSTION & LWP ENGINE ---
            approved_leaves_this_month = LeaveRequest.objects.filter(
                employee=employee, start_date__lte=end_date, end_date__gte=start_date, status='APPROVED'
            )
            
            total_approved_leaves_taken = Decimal('0.00')
            lwp_days = Decimal('0.00')
            
            for leave in approved_leaves_this_month:
                days_taken = safe_decimal(leave.days_count)
                total_approved_leaves_taken += days_taken
                
                try:
                    balance_record = LeaveBalance.objects.get(employee=employee, leave_type=leave.leave_type)
                    available_bal = safe_decimal(balance_record.balance)
                    
                    if available_bal < Decimal('0.00'):
                        overdraft = abs(available_bal)
                        lwp_days += overdraft if overdraft <= days_taken else days_taken
                except LeaveBalance.DoesNotExist:
                    lwp_days += days_taken
                    
            total_calendar_days = safe_decimal(num_days_in_month)
            paid_days = total_calendar_days - lwp_days
            
            # 🛡️ SECURITY FIX: Explicit Decimal Casting to prevent Float vs Decimal Crash
            proration = Decimal(str(paid_days / total_calendar_days)) if total_calendar_days > Decimal('0.00') else Decimal('1.00')

            total_earnings = Decimal('0.00')
            total_deductions = Decimal('0.00')
            
            actual_basic_earned = Decimal('0.00')

            active_components = profile.salary_components.filter(effective_to__isnull=True).select_related('component')
            
            # First Pass: Calculate Earnings
            for comp in active_components:
                comp_amt = safe_decimal(comp.monthly_amount)
                
                if comp.component.component_type == 'EARNING':
                    if config.prorate_earnings_by_lwp:
                        amt = (comp_amt * proration).quantize(Decimal('0.00'))
                    else:
                        amt = comp_amt.quantize(Decimal('0.00'))
                        
                    earnings_json[comp.component.name] = str(amt)
                    total_earnings += amt
                    
                    if "BASIC" in comp.component.name.upper():
                        actual_basic_earned = amt

            # Second Pass: Calculate Deductions
            for comp in active_components:
                if comp.component.component_type in ['DEDUCTION', 'DEDUCTION_POST']:
                    comp_name = comp.component.name.upper()
                    
                    if "PF" in comp_name or "PROVIDENT FUND" in comp_name:
                        if config.epf_calculation_mode == 'FIXED_WAGE_CEILING':
                            target_wage = safe_decimal(config.epf_wage_ceiling)
                            if config.prorate_deductions_by_lwp:
                                target_wage = (target_wage * proration).quantize(Decimal('0.00'))
                            amt = (target_wage * (safe_decimal(config.epf_employee_percentage) / Decimal('100.00'))).quantize(Decimal('0.00'))
                        else:
                            amt = (actual_basic_earned * (safe_decimal(config.epf_employee_percentage) / Decimal('100.00'))).quantize(Decimal('0.00'))
                    else:
                        comp_amt = safe_decimal(comp.monthly_amount)
                        if config.prorate_deductions_by_lwp:
                            amt = (comp_amt * proration).quantize(Decimal('0.00'))
                        else:
                            amt = comp_amt.quantize(Decimal('0.00'))
                    
                    deductions_json[comp.component.name] = str(amt)
                    
                    if comp.component.component_type == 'DEDUCTION':
                        total_deductions += amt

            gross = total_earnings + var_additions
            net = gross - (total_deductions + var_deductions)

            PayStatement.objects.create(
                payroll_run=payroll_run, employee=employee, 
                total_calendar_days=total_calendar_days,
                approved_leave_days=total_approved_leaves_taken,
                lwp_days=lwp_days, total_paid_days=paid_days, 
                earnings_breakdown=earnings_json, deductions_breakdown=deductions_json,
                total_variable_additions=var_additions, total_variable_deductions=var_deductions,
                system_calculated_gross=gross, final_gross_pay=gross, net_payable=net
            )

        elif profile.pay_basis == 'HOURLY':
            hours_agg = TimesheetEntry.objects.filter(employee=employee, date__gte=start_date, date__lte=end_date, status='APPROVED').aggregate(total=Sum('hours_worked'))
            total_hours = safe_decimal(hours_agg.get('total'))
            base_rate = safe_decimal(profile.base_rate)
            hourly_gross = total_hours * base_rate
            
            earnings_json['Hourly Pay'] = str(hourly_gross)
            total_deductions = Decimal('0.00')
            for comp in profile.salary_components.filter(effective_to__isnull=True, component__component_type='DEDUCTION'):
                comp_amt = safe_decimal(comp.monthly_amount)
                amt = round(comp_amt, 2)
                deductions_json[comp.component.name] = str(amt)
                total_deductions += amt

            gross = hourly_gross + var_additions
            net = gross - (total_deductions + var_deductions)

            PayStatement.objects.create(
                payroll_run=payroll_run, employee=employee, 
                total_calendar_days=safe_decimal(num_days_in_month),
                total_payable_hours=total_hours,
                earnings_breakdown=earnings_json, deductions_breakdown=deductions_json,
                total_variable_additions=var_additions, total_variable_deductions=var_deductions,
                system_calculated_gross=gross, final_gross_pay=gross, net_payable=net
            )

        elif profile.pay_basis == 'VENDOR_BILLED':
            hours_agg = TimesheetEntry.objects.filter(employee=employee, date__gte=start_date, date__lte=end_date, status='APPROVED').aggregate(total=Sum('hours_worked'))
            total_hours = safe_decimal(hours_agg.get('total'))
            agency = profile.vendor_agency_name or "Unknown Vendor"
            
            current_tracker = safe_decimal(vendor_hours_tracker.get(agency, '0.00'))
            vendor_hours_tracker[agency] = current_tracker + total_hours

    for vendor_name, hours in vendor_hours_tracker.items():
        VendorReconciliation.objects.create(payroll_run=payroll_run, vendor_agency_name=vendor_name, system_logged_hours=safe_decimal(hours))

    return payroll_run