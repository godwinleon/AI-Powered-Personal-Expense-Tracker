import json
from django.shortcuts import render, redirect
from django.contrib.auth import login, authenticate, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Sum, Count, Avg
from django.utils import timezone
from .models import User, Expense, Category, Budget, Anomaly, ChatHistory
from .forms import RegistrationForm, ExpenseForm, CSVUploadForm, BudgetForm
from .utils import predict_next_month, check_anomalies, categorize_expense, generate_recommendations
from .ocr_utils import process_receipt_image
from .chat_logic import get_response
import os
from django.core.files.storage import FileSystemStorage
import pandas as pd
from datetime import datetime, timedelta
from collections import defaultdict
import calendar

def home(request):
    return render(request, 'tracker/home.html')

def register(request):
    if request.method == 'POST':
        form = RegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Registration successful!")
            return redirect('tracker:dashboard')
    else:
        form = RegistrationForm()
    return render(request, 'tracker/register.html', {'form': form})

@login_required
def dashboard(request):
    now = timezone.now()
    expenses = Expense.objects.filter(user=request.user)
    
    # Check for anomalies periodically (not every request in production, but here it's fine)
    check_anomalies(request.user)
    
    total_expenses_month = expenses.filter(date__month=now.month, date__year=now.year).aggregate(Sum('amount'))['amount__sum'] or 0
    
    # Prediction
    predicted = predict_next_month(request.user)
    
    # Anomalies
    anomalies_count = expenses.filter(is_anomaly=True).count()
    
    # Recent Expenses
    recent_expenses = expenses.order_by('-date')[:5]
    
    # Chart Data (last 7 days)
    # Optimized Chart Data (last 7 days - Single Query)
    seven_days_ago = now - timezone.timedelta(days=7)
    daily_sums = expenses.filter(date__gte=seven_days_ago.date())\
                        .values('date')\
                        .annotate(total=Sum('amount'))\
                        .order_by('date')
    
    sums_dict = {item['date']: item['total'] for item in daily_sums}
    
    chart_labels = []
    chart_data = []
    for i in range(6, -1, -1):
        day = (now - timezone.timedelta(days=i)).date()
        chart_labels.append(day.strftime("%b %d"))
        chart_data.append(float(sums_dict.get(day, 0)))
        
    # Category Data for Pie Chart
    cat_data_qs = expenses.values('category__name').annotate(total=Sum('amount'))
    cat_labels = [item['category__name'] or 'Uncategorized' for item in cat_data_qs]
    cat_data = [float(item['total']) for item in cat_data_qs]
    
    # Budget Usage
    budgets = Budget.objects.filter(user=request.user, month=now.month, year=now.year)
    
    # Priority 1: Check for an "Overall" budget (category=None)
    overall_budget = budgets.filter(category=None).first()
    
    if overall_budget:
        total_budget = float(overall_budget.limit)
    else:
        # Priority 2: Fallback to sum of individual category budgets
        cat_budget_sum = budgets.aggregate(Sum('limit'))['limit__sum']
        total_budget = float(cat_budget_sum) if cat_budget_sum else 5000.0 # Default fallback
    
    # Safeguard against zero budget to prevent division by zero error
    if total_budget <= 0:
        total_budget = 5000.0
        
    # Calculate percentage
    budget_usage_percent = round((float(total_expenses_month) / total_budget) * 100)
    
    # Financial Health Score (Mockup logic)
    # Factor 1: Budget usage (0-50 pts)
    health_pts = 50 - (budget_usage_percent // 2)
    # Factor 2: Anomalies (0-20 pts)
    health_pts += max(0, 20 - (anomalies_count * 5))
    # Factor 3: Savings Rate (0-30 pts)
    savings_rate = 15 # Mockup
    health_pts += savings_rate
    health_score = min(100, max(0, health_pts))

    # Top Category
    top_cat = expenses.values('category__name').annotate(total=Sum('amount')).order_by('-total').first()
    top_category_name = top_cat['category__name'] if top_cat else "None"

    context = {
        'total_expenses_month': total_expenses_month,
        'predicted_next_month': predicted,
        'anomalies_count': anomalies_count,
        'recent_expenses': recent_expenses,
        'chart_labels': json.dumps(chart_labels),
        'chart_data': json.dumps(chart_data),
        'cat_labels': json.dumps(cat_labels),
        'cat_data': json.dumps(cat_data),
        'budget_usage_percent': budget_usage_percent,
        'health_score': health_score,
        'savings_rate': savings_rate,
        'top_category_name': top_category_name,
        'total_budget': total_budget,
        'recommendations': generate_recommendations(request.user),
    }

    return render(request, 'tracker/dashboard.html', context)

@login_required
def add_expense(request):
    if request.method == 'POST':
        form = ExpenseForm(request.POST)
        if form.is_valid():
            expense = form.save(commit=False)
            expense.user = request.user
            # Auto categorization if no category selected
            if not expense.category:
                expense.category = categorize_expense(expense.description)
            expense.save()
            messages.success(request, "Expense added successfully!")
            return redirect('tracker:dashboard')
    else:
        form = ExpenseForm()
    return render(request, 'tracker/expense_form.html', {'form': form, 'title': 'Add Expense'})

@login_required
def delete_expense(request, pk):
    expense = Expense.objects.filter(user=request.user, pk=pk).first()
    if expense:
        expense.delete()
        messages.success(request, "Transaction removed successfully.")
    else:
        messages.error(request, "Transaction not found.")
    return redirect('tracker:expense_list')

@login_required
def expense_list(request):
    expenses = Expense.objects.filter(user=request.user)
    
    month = request.GET.get('month')
    year = request.GET.get('year')
    
    if month:
        expenses = expenses.filter(date__month=month)
    if year:
        expenses = expenses.filter(date__year=year)
        
    expenses = expenses.order_by('-date')
    
    current_year = timezone.now().year
    years = range(current_year - 5, current_year + 2)
    
    import calendar
    months = [{'num': str(i), 'name': calendar.month_name[i]} for i in range(1, 13)]
    
    context = {
        'expenses': expenses,
        'months': months,
        'years': years,
        'selected_month': month,
        'selected_year': str(year) if year else ""
    }
    return render(request, 'tracker/expense_list.html', context)

@login_required
def upload_csv(request):
    if request.method == 'POST':
        form = CSVUploadForm(request.POST, request.FILES)
        if form.is_valid():
            csv_file = request.FILES['csv_file']
            df = pd.read_csv(csv_file)
            for _, row in df.iterrows():
                try:
                    date_str = row['Date']
                    amount = row['Amount']
                    desc = row['Description']
                    category = None
                    if 'Category' in row and pd.notna(row['Category']):
                        category, _ = Category.objects.get_or_create(name=row['Category'])
                    else:
                        category = categorize_expense(desc)
                    Expense.objects.create(
                        user=request.user,
                        date=datetime.strptime(date_str, '%Y-%m-%d').date(),
                        amount=amount,
                        description=desc,
                        category=category
                    )
                except Exception as e:
                    print(f"Error processing row: {e}")
            messages.success(request, "CSV uploaded and processed!")
            return redirect('tracker:dashboard')
    else:
        form = CSVUploadForm()
    return render(request, 'tracker/upload_csv.html', {'form': form})

@login_required
def upload_receipt(request):
    if request.method == 'POST' and request.FILES.get('receipt_image'):
        receipt = request.FILES['receipt_image']
        fs = FileSystemStorage()
        
        filename = fs.save(receipt.name, receipt)
        file_path = fs.path(filename)
        
        try:
            data, error = process_receipt_image(file_path)
            
            if error:
                messages.error(request, f"OCR Error: {error}")
            else:
                amount = data.get('amount') or 0.0
                desc = data.get('description') or 'OCR Added Expense'
                date = data.get('date') or timezone.now().date()
                
                category = categorize_expense(desc)
                
                Expense.objects.create(
                    user=request.user,
                    amount=amount,
                    description=desc,
                    date=date,
                    category=category
                )
                messages.success(request, f"Receipt processed! Extracted amount ₹{amount}")
                
        except Exception as e:
            messages.error(request, f"Error processing receipt: {str(e)}")
        finally:
            if os.path.exists(file_path):
                os.remove(file_path)
                
    return redirect('tracker:dashboard')

@login_required
def budget_list(request):
    budgets = Budget.objects.filter(user=request.user).order_by('-year', '-month')
    return render(request, 'tracker/budget_list.html', {'budgets': budgets})

@login_required
def add_budget(request):
    if request.method == 'POST':
        form = BudgetForm(request.POST)
        if form.is_valid():
            budget = form.save(commit=False)
            budget.user = request.user
            budget.save()
            messages.success(request, "Budget limit set successfully!")
            return redirect('tracker:budget_list')
    else:
        now = timezone.now()
        form = BudgetForm(initial={'month': now.month, 'year': now.year})
    return render(request, 'tracker/budget_form.html', {'form': form, 'title': 'Set Budget Plan'})

@login_required
def delete_budget(request, pk):
    budget = Budget.objects.filter(user=request.user, pk=pk).first()
    if budget:
        budget.delete()
        messages.success(request, "Budget plan removed.")
    else:
        messages.error(request, "Budget plan not found.")
    return redirect('tracker:budget_list')



@login_required
def analysis(request):
    expenses = Expense.objects.filter(user=request.user)
    
    # Heatmap data mockup
    days_of_week = []
    days_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    days_abbr = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    
    max_total = 0
    raw_days = []
    for i in range(7):
        day_num = (i + 2) if i < 6 else 1
        total = expenses.filter(date__week_day=day_num).aggregate(Sum('amount'))['amount__sum'] or 0
        raw_days.append(float(total))
        if float(total) > max_total:
            max_total = float(total)
            
    for i in range(7):
        intensity = (raw_days[i] / max_total) if max_total > 0 else 0
        days_of_week.append({
            'name': days_names[i],
            'abbr': days_abbr[i],
            'total': raw_days[i],
            'intensity': intensity
        })

    return render(request, 'tracker/analysis.html', {
        'days_of_week': days_of_week,
        'recommendations': generate_recommendations(request.user),
    })



@login_required
def profile(request):
    """User profile page with activity stats."""
    now = timezone.now()
    expenses = Expense.objects.filter(user=request.user)
    total_expenses = expenses.count()
    total_spent = expenses.aggregate(Sum('amount'))['amount__sum'] or 0
    this_month_count = expenses.filter(date__month=now.month, date__year=now.year).count()
    budgets_set = Budget.objects.filter(user=request.user).count()
    return render(request, 'tracker/profile.html', {
        'total_expenses': total_expenses,
        'total_spent': float(total_spent),
        'this_month_count': this_month_count,
        'budgets_set': budgets_set,
    })

def logout_user(request):
    logout(request)
    request.session.flush()  # Completely wipe the session data
    messages.info(request, "All sessions have been cleared. You are now logged out.")
    return redirect('tracker:home')


@login_required
def reports(request):
    """Generate Daily, Weekly, and Monthly expense reports."""
    now = timezone.now()
    today = now.date()
    expenses = Expense.objects.filter(user=request.user)

    # ── DAILY REPORT: last 30 days ──────────────────────────────────────────
    daily_labels = []
    daily_data = []
    daily_counts = []
    thirty_days_ago = today - timedelta(days=29)
    daily_qs = (
        expenses.filter(date__gte=thirty_days_ago)
        .values('date')
        .annotate(total=Sum('amount'), count=Count('id'))
        .order_by('date')
    )
    daily_dict = {item['date']: item for item in daily_qs}
    for i in range(29, -1, -1):
        d = today - timedelta(days=i)
        daily_labels.append(d.strftime('%b %d'))
        entry = daily_dict.get(d, {})
        daily_data.append(float(entry.get('total', 0)))
        daily_counts.append(entry.get('count', 0))

    daily_total = sum(daily_data)
    daily_avg = daily_total / 30
    daily_max = max(daily_data) if daily_data else 0
    daily_max_day = daily_labels[daily_data.index(daily_max)] if daily_max > 0 else 'N/A'

    # Daily category breakdown (last 30 days)
    daily_cat_qs = (
        expenses.filter(date__gte=thirty_days_ago)
        .values('category__name')
        .annotate(total=Sum('amount'))
        .order_by('-total')[:6]
    )
    daily_cat_labels = [c['category__name'] or 'Uncategorized' for c in daily_cat_qs]
    daily_cat_data = [float(c['total']) for c in daily_cat_qs]

    # ── WEEKLY REPORT: last 12 weeks ────────────────────────────────────────
    weekly_labels = []
    weekly_data = []
    weekly_counts = []
    for w in range(11, -1, -1):
        week_start = today - timedelta(days=today.weekday()) - timedelta(weeks=w)
        week_end = week_start + timedelta(days=6)
        total = expenses.filter(date__gte=week_start, date__lte=week_end).aggregate(
            total=Sum('amount'), count=Count('id')
        )
        weekly_labels.append(f"{week_start.strftime('%b %d')}")
        weekly_data.append(float(total['total'] or 0))
        weekly_counts.append(total['count'] or 0)

    weekly_total = sum(weekly_data)
    weekly_avg = weekly_total / 12
    weekly_max = max(weekly_data) if weekly_data else 0
    weekly_max_week = weekly_labels[weekly_data.index(weekly_max)] if weekly_max > 0 else 'N/A'

    # Weekly category breakdown (last 12 weeks)
    twelve_weeks_ago = today - timedelta(weeks=12)
    weekly_cat_qs = (
        expenses.filter(date__gte=twelve_weeks_ago)
        .values('category__name')
        .annotate(total=Sum('amount'))
        .order_by('-total')[:6]
    )
    weekly_cat_labels = [c['category__name'] or 'Uncategorized' for c in weekly_cat_qs]
    weekly_cat_data = [float(c['total']) for c in weekly_cat_qs]

    # This week vs last week comparison
    this_week_start = today - timedelta(days=today.weekday())
    last_week_start = this_week_start - timedelta(weeks=1)
    this_week_total = expenses.filter(date__gte=this_week_start).aggregate(Sum('amount'))['amount__sum'] or 0
    last_week_total = expenses.filter(date__gte=last_week_start, date__lt=this_week_start).aggregate(Sum('amount'))['amount__sum'] or 0
    week_change_pct = 0
    if last_week_total > 0:
        week_change_pct = round(((float(this_week_total) - float(last_week_total)) / float(last_week_total)) * 100, 1)

    # ── MONTHLY REPORT: last 12 months ──────────────────────────────────────
    monthly_labels = []
    monthly_data = []
    monthly_counts = []
    for m in range(11, -1, -1):
        # go back m months from current
        year = today.year
        month = today.month - m
        while month <= 0:
            month += 12
            year -= 1
        total = expenses.filter(date__month=month, date__year=year).aggregate(
            total=Sum('amount'), count=Count('id')
        )
        monthly_labels.append(f"{calendar.month_abbr[month]} {year}")
        monthly_data.append(float(total['total'] or 0))
        monthly_counts.append(total['count'] or 0)

    monthly_total_12 = sum(monthly_data)
    monthly_avg = monthly_total_12 / 12
    monthly_max = max(monthly_data) if monthly_data else 0
    monthly_max_month = monthly_labels[monthly_data.index(monthly_max)] if monthly_max > 0 else 'N/A'

    # Monthly category breakdown (last 12 months)
    twelve_months_ago = today.replace(year=today.year - 1)
    monthly_cat_qs = (
        expenses.filter(date__gte=twelve_months_ago)
        .values('category__name')
        .annotate(total=Sum('amount'))
        .order_by('-total')[:6]
    )
    monthly_cat_labels = [c['category__name'] or 'Uncategorized' for c in monthly_cat_qs]
    monthly_cat_data = [float(c['total']) for c in monthly_cat_qs]

    # This month vs last month comparison
    this_month_total = expenses.filter(date__month=today.month, date__year=today.year).aggregate(Sum('amount'))['amount__sum'] or 0
    lm = today.month - 1 or 12
    lm_year = today.year if today.month > 1 else today.year - 1
    last_month_total = expenses.filter(date__month=lm, date__year=lm_year).aggregate(Sum('amount'))['amount__sum'] or 0
    month_change_pct = 0
    if last_month_total > 0:
        month_change_pct = round(((float(this_month_total) - float(last_month_total)) / float(last_month_total)) * 100, 1)

    context = {
        # Daily
        'daily_labels': json.dumps(daily_labels),
        'daily_data': json.dumps(daily_data),
        'daily_counts': json.dumps(daily_counts),
        'daily_total': round(daily_total, 2),
        'daily_avg': round(daily_avg, 2),
        'daily_max': round(daily_max, 2),
        'daily_max_day': daily_max_day,
        'daily_cat_labels': json.dumps(daily_cat_labels),
        'daily_cat_data': json.dumps(daily_cat_data),
        # Weekly
        'weekly_labels': json.dumps(weekly_labels),
        'weekly_data': json.dumps(weekly_data),
        'weekly_counts': json.dumps(weekly_counts),
        'weekly_total': round(weekly_total, 2),
        'weekly_avg': round(weekly_avg, 2),
        'weekly_max': round(weekly_max, 2),
        'weekly_max_week': weekly_max_week,
        'weekly_cat_labels': json.dumps(weekly_cat_labels),
        'weekly_cat_data': json.dumps(weekly_cat_data),
        'this_week_total': float(this_week_total),
        'last_week_total': float(last_week_total),
        'week_change_pct': week_change_pct,
        # Monthly
        'monthly_labels': json.dumps(monthly_labels),
        'monthly_data': json.dumps(monthly_data),
        'monthly_counts': json.dumps(monthly_counts),
        'monthly_total_12': round(monthly_total_12, 2),
        'monthly_avg': round(monthly_avg, 2),
        'monthly_max': round(monthly_max, 2),
        'monthly_max_month': monthly_max_month,
        'monthly_cat_labels': json.dumps(monthly_cat_labels),
        'monthly_cat_data': json.dumps(monthly_cat_data),
        'this_month_total': float(this_month_total),
        'last_month_total': float(last_month_total),
        'month_change_pct': month_change_pct,
        'current_month_name': calendar.month_name[today.month],
    }
    return render(request, 'tracker/reports.html', context)


@login_required
def chat_reply(request):
    """AJAX endpoint for the AI Assistant."""
    if request.method == 'POST':
        try:
            from django.http import JsonResponse
            data = json.loads(request.body)
            user_message = data.get('message', '')
            
            if not user_message:
                return JsonResponse({'response': "I didn't catch that. Could you repeat?"})
            
            # Use NLP logic to get response
            ai_response = get_response(request.user, user_message)
            
            # Save to history
            ChatHistory.objects.create(
                user=request.user,
                message=user_message,
                response=ai_response
            )
            
            return JsonResponse({'response': ai_response})
            
        except Exception as e:
            from django.http import JsonResponse
            return JsonResponse({'response': f"Sorry, I'm having trouble thinking right now. ({str(e)})"}, status=500)
    
    from django.http import JsonResponse
    return JsonResponse({'error': 'Invalid request'}, status=400)
