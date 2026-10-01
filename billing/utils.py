import ast
import operator
import datetime
from decimal import Decimal

# Strictly limit allowed operations to prevent arbitrary code execution
ALLOWED_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,
}

def get_billing_metrics(employee, start_date, end_date):
    """
    Enterprise Pro-ration Engine:
    Calculates both Calendar-based and Workable-based metrics.
    """
    from attendance.models import Holiday, LeaveRequest

    cal_days = (end_date - start_date).days + 1
    work_days = 0
    cal_leaves_taken = 0
    work_leaves_taken = 0

    holiday_dates = set(Holiday.objects.filter(
        date__range=(start_date, end_date), is_mandatory=True
    ).values_list('date', flat=True))

    approved_leaves = LeaveRequest.objects.filter(
        employee=employee, status='APPROVED', 
        start_date__lte=end_date, end_date__gte=start_date
    )
    
    leave_dates = set()
    for leave in approved_leaves:
        l_start = max(start_date, leave.start_date)
        l_end = min(end_date, leave.end_date)
        for i in range((l_end - l_start).days + 1):
            leave_dates.add(l_start + datetime.timedelta(days=i))

    for i in range(cal_days):
        current_day = start_date + datetime.timedelta(days=i)
        is_weekend = current_day.weekday() >= 5 # 5=Sat, 6=Sun
        is_holiday = current_day in holiday_dates

        # Track Calendar Leaves (Includes weekends/holidays if they fall during a leave)
        if current_day in leave_dates:
            cal_leaves_taken += 1

        # Track Workable Days and Workable Leaves
        if not is_weekend and not is_holiday:
            work_days += 1
            if current_day in leave_dates:
                work_leaves_taken += 1

    # NEW: Total Days Present (Including weekends, minus leaves)
    cal_worked_days = cal_days - cal_leaves_taken
    
    # Total Work Days Present (Excluding weekends, minus working leaves)
    worked_days = work_days - work_leaves_taken

    return {
        'cal_days': Decimal(cal_days),
        'cal_worked_days': Decimal(cal_worked_days),
        'work_days': Decimal(work_days),
        'worked_days': Decimal(worked_days),
        'leaves': Decimal(work_leaves_taken) # Defaulting 'leaves' to work_leaves for standard formulas
    }

def evaluate_formula(formula, variables):
    """
    Safely parses and evaluates a mathematical string.
    """
    # FIX: Convert percentages (e.g. 18%) to decimals (e.g. /100) automatically
    formula = formula.replace('%', '/100')

    def _eval(node):
        if isinstance(node, ast.Constant): # Python 3.8+
            return Decimal(str(node.value))
        elif isinstance(node, ast.Num): # Fallback for older python versions
            return Decimal(str(node.n))
        elif isinstance(node, ast.Name):
            if node.id in variables:
                return Decimal(str(variables[node.id]))
            raise ValueError(f"Unknown variable used in formula: {node.id}")
        elif isinstance(node, ast.BinOp):
            left = _eval(node.left)
            right = _eval(node.right)
            if type(node.op) in ALLOWED_OPERATORS:
                return ALLOWED_OPERATORS[type(node.op)](left, right)
            raise ValueError("Unsupported operator")
        elif isinstance(node, ast.UnaryOp):
            operand = _eval(node.operand)
            if type(node.op) in ALLOWED_OPERATORS:
                return ALLOWED_OPERATORS[type(node.op)](operand)
            raise ValueError("Unsupported unary operator")
        else:
            raise ValueError("Unsupported expression type")
            
    try:
        tree = ast.parse(formula, mode='eval')
        result = _eval(tree.body)
        return result.quantize(Decimal('0.01'))
    except Exception as e:
        return Decimal('0.00')