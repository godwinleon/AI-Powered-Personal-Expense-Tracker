import os
import django
import json
from django.utils import timezone
from django.db.models import Sum

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from tracker.models import User, Expense, Budget, Category
from tracker.utils import predict_next_month, check_anomalies, categorize_expense, generate_recommendations

def debug_dashboard():
    user = User.objects.first() # Assume first user for debugging
    if not user:
        print("No user found")
        return

    print(f"Debug for user: {user.username}")
    now = timezone.now()
    expenses = Expense.objects.filter(user=user)
    
    try:
        total_expenses_month = expenses.filter(date__month=now.month, date__year=now.year).aggregate(Sum('amount'))['amount__sum'] or 0
        print(f"Total expenses: {total_expenses_month}")
        
        predicted = predict_next_month(user)
        anomalies_count = expenses.filter(is_anomaly=True).count()
        recent_expenses = expenses.order_by('-date')[:5]
        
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
            
        cat_data_qs = expenses.values('category__name').annotate(total=Sum('amount'))
        cat_labels = [item['category__name'] or 'Uncategorized' for item in cat_data_qs]
        cat_data = [float(item['total']) for item in cat_data_qs]
        
        budgets = Budget.objects.filter(user=user, month=now.month, year=now.year)
        overall_budget = budgets.filter(category=None).first()
        
        if overall_budget:
            total_budget = float(overall_budget.limit)
            print(f"Found overall budget: {total_budget}")
        else:
            cat_budget_sum = budgets.aggregate(Sum('limit'))['limit__sum']
            total_budget = float(cat_budget_sum) if cat_budget_sum else 5000.0
            print(f"Fallback/Sum budget: {total_budget}")
            
        if total_budget <= 0:
            total_budget = 5000.0
            
        budget_usage_percent = round((float(total_expenses_month) / total_budget) * 100)
        print(f"Usage percent: {budget_usage_percent}")
        
        health_pts = 50 - (budget_usage_percent // 2)
        health_pts += max(0, 20 - (anomalies_count * 5))
        savings_rate = 15
        health_pts += savings_rate
        health_score = min(100, max(0, health_pts))
        print(f"Health score: {health_score}")

        top_cat = expenses.values('category__name').annotate(total=Sum('amount')).order_by('-total').first()
        top_category_name = top_cat['category__name'] if top_cat else "None"
        print(f"Top category: {top_category_name}")
        
        print("Backend data processed successfully!")
        
    except Exception as e:
        print(f"ERROR OCCURRED: {type(e).__name__}: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    debug_dashboard()
