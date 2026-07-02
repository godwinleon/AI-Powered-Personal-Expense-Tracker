import pandas as pd
import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LinearRegression
from sklearn.feature_extraction.text import TfidfVectorizer
import joblib
import os
from django.conf import settings
from .models import Expense, Anomaly, Category

MODEL_DIR = os.path.join(os.path.dirname(__file__), 'ml_models')
if not os.path.exists(MODEL_DIR):
    os.makedirs(MODEL_DIR)

# Simple ML model to predict next month expenses
def predict_next_month(user):
    expenses = Expense.objects.filter(user=user).order_by('date')
    if expenses.count() < 5:
        return 0
    
    df = pd.DataFrame(list(expenses.values('amount', 'date')))
    df['amount'] = df['amount'].astype(float)
    df['date'] = pd.to_datetime(df['date'])
    df['month'] = df['date'].dt.month
    df['year'] = df['date'].dt.year
    
    monthly = df.groupby(['year', 'month'])['amount'].sum().reset_index()
    monthly['time_idx'] = np.arange(len(monthly))
    
    if len(monthly) < 2:
        return float(monthly['amount'].iloc[-1]) if not monthly.empty else 0
    
    model = LinearRegression()
    model.fit(monthly[['time_idx']], monthly['amount'])
    
    next_idx = len(monthly)
    prediction = model.predict([[next_idx]])
    return round(float(prediction[0]), 2)

# Anomaly detection using Isolation Forest
def check_anomalies(user):
    expenses = Expense.objects.filter(user=user)
    if expenses.count() < 10:
        return
    
    # Automatic flagging for 0-amount expenses as "Unauthorized"
    zero_expenses = expenses.filter(amount=0)
    for exp in zero_expenses:
        if not exp.is_anomaly:
            exp.is_anomaly = True
            exp.save()
            Anomaly.objects.update_or_create(
                expense=exp,
                defaults={'score': -1.0, 'reason': 'Unauthorized Bill: Zero amount detected.'}
            )

    df = pd.DataFrame(list(expenses.values('id', 'amount')))
    df['amount'] = df['amount'].astype(float)
    model = IsolationForest(contamination=0.1, random_state=42)
    df['anomaly_score'] = model.fit_predict(df[['amount']])
    
    # -1 indicates anomaly
    anomalies = df[df['anomaly_score'] == -1]
    
    for _, row in anomalies.iterrows():
        expense = Expense.objects.get(id=row['id'])
        if not expense.is_anomaly:
            expense.is_anomaly = True
            expense.save()
            Anomaly.objects.update_or_create(
                expense=expense,
                defaults={'score': -1.0, 'reason': 'Unusually high transaction amount detected.'}
            )

# Automatic categorization using Random Forest or Keywords
def categorize_expense(description):
    desc = description.lower()
    
    # Try loading ML model first
    model_path = os.path.join(MODEL_DIR, 'categorizer.joblib')
    vectorizer_path = os.path.join(MODEL_DIR, 'vectorizer.joblib')
    
    if os.path.exists(model_path) and os.path.exists(vectorizer_path):
        try:
            model = joblib.load(model_path)
            vectorizer = joblib.load(vectorizer_path)
            X = vectorizer.transform([desc])
            pred_id = model.predict(X)[0]
            return Category.objects.get(id=pred_id)
        except Exception as e:
            print(f"ML Categorization failed: {e}")

    # Fallback to key-word matching
    mapping = {
        'food': ['restaurant', 'food', 'lunch', 'dinner', 'pizza', 'burger', 'zomato', 'swiggy'],
        'travel': ['uber', 'ola', 'taxi', 'bus', 'train', 'flight', 'petrol', 'fuel'],
        'shopping': ['amazon', 'flipkart', 'myntra', 'clothes', 'shoes'],
        'bills': ['electricity', 'water', 'rent', 'recharge', 'mobile', 'internet'],
        'entertainment': ['netflix', 'movie', 'cinema', 'game', 'spotify'],
    }
    
    for cat_name, keywords in mapping.items():
        if any(kw in desc for kw in keywords):
            category, _ = Category.objects.get_or_create(name=cat_name.capitalize())
            return category
    
    other, _ = Category.objects.get_or_create(name='Others')
    return other

def train_categorizer_model():
    """Trains a Random Forest model on all existing labeled expenses"""
    expenses = Expense.objects.filter(category__isnull=False).select_related('category')
    if expenses.count() < 10:
        return False, "Insufficient data (min 10 labeled expenses)."
    
    data = []
    for exp in expenses:
        data.append({'text': exp.description.lower(), 'cat_id': exp.category.id})
    
    df = pd.DataFrame(data)
    
    # Feature extraction
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), max_features=1000)
    X = vectorizer.fit_transform(df['text'])
    y = df['cat_id']
    
    # Train model
    model = RandomForestClassifier(n_estimators=100, random_state=42)
    model.fit(X, y)
    
    # Persist
    joblib.dump(model, os.path.join(MODEL_DIR, 'categorizer.joblib'))
    joblib.dump(vectorizer, os.path.join(MODEL_DIR, 'vectorizer.joblib'))
    
    return True, "Categorizer model trained and saved successfully."

def generate_recommendations(user):
    """Generates personalized financial suggestions based on user data"""
    from django.db.models import Sum, Count
    from django.utils import timezone
    from .models import Expense, Budget, Category
    
    recs = []
    now = timezone.now()
    
    # 1. Budget Alerts
    budgets = Budget.objects.filter(user=user, month=now.month, year=now.year).select_related('category')
    
    # Pre-calculate total monthly spending for "Overall" budget checks
    total_monthly_spent = float(Expense.objects.filter(user=user, date__month=now.month, date__year=now.year).aggregate(Sum('amount'))['amount__sum'] or 0)
    
    # Get spending map for category budgets
    cat_spend = Expense.objects.filter(
        user=user, 
        category__in=[b.category for b in budgets if b.category],
        date__month=now.month, 
        date__year=now.year
    ).values('category').annotate(total=Sum('amount'))
    
    spend_map = {item['category']: float(item['total']) for item in cat_spend}
    
    for b in budgets:
        if b.category:
            spent = spend_map.get(b.category.id, 0)
            cat_name = b.category.name
        else:
            # Overall budget case
            spent = total_monthly_spent
            cat_name = "Overall"
            
        limit = float(b.limit)
        if limit <= 0: continue
            
        usage = (spent / limit) * 100
        if usage > 90:
            recs.append({
                'type': 'warning',
                'icon': 'fas fa-exclamation-triangle',
                'title': f'Critical: {cat_name} Budget',
                'text': f'You have used {usage:.1f}% of your {cat_name} limit. Try to cut back for the rest of the month.'
            })
        elif usage > 70:
            recs.append({
                'type': 'info',
                'icon': 'fas fa-info-circle',
                'title': f'Budget Alert: {cat_name}',
                'text': f'You are at {usage:.1f}% of your monthly limit for {cat_name}.'
            })

    # 2. Category Insights
    top_cat = Expense.objects.filter(user=user, date__month=now.month).values('category__name').annotate(total=Sum('amount')).order_by('-total').first()
    if top_cat and top_cat['category__name'] == 'Food':
        recs.append({
            'type': 'suggestion',
            'icon': 'fas fa-utensils',
            'title': 'Dining Habit Detected',
            'text': 'Your highest expenditure is on Food. Cooking at home could save you roughly 15% this month.'
        })

    # 3. Anomaly Insights
    anomalies = Expense.objects.filter(user=user, is_anomaly=True, date__month=now.month).count()
    if anomalies > 0:
        recs.append({
            'type': 'danger',
            'icon': 'fas fa-shield-alt',
            'title': 'Unusual Activity',
            'text': f'AI detected {anomalies} unusual transaction(s) this month. Please review them in your transaction list.'
        })
    
    # 4. Savings Rule (50-30-20 check)
    total_spent = Expense.objects.filter(user=user, date__month=now.month).aggregate(Sum('amount'))['amount__sum'] or 0
    # Assume a mock income of 50k for demo purposes, or try to infer from "Salary" category if it exists
    mock_income = 50000 
    needs_limit = mock_income * 0.5
    if float(total_spent) > needs_limit:
        recs.append({
            'type': 'warning',
            'icon': 'fas fa-balance-scale',
            'title': '50/30/20 Rule Check',
            'text': f'Your spending (₹{total_spent}) has crossed 50% of typical monthly allocations. Consider prioritizing essentials.'
        })

    # 5. Month-over-Month Trend
    last_month = now.replace(day=1) - timezone.timedelta(days=1)
    spent_now = total_spent
    spent_last = Expense.objects.filter(user=user, date__month=last_month.month, date__year=last_month.year).aggregate(Sum('amount'))['amount__sum'] or 0
    
    if spent_last > 0:
        diff = ((float(spent_now) - float(spent_last)) / float(spent_last)) * 100
        if diff > 15:
            recs.append({
                'type': 'danger',
                'icon': 'fas fa-chart-line',
                'title': 'High Spending Growth',
                'text': f'You are spending {diff:.1f}% more than last month. Check your lifestyle expenses.'
            })
        elif diff < -10:
            recs.append({
                'type': 'success',
                'icon': 'fas fa-piggy-bank',
                'title': 'Savings Master',
                'text': f'Great! You have reduced your spending by {abs(diff):.1f}% compared to last month.'
            })

    # 6. Investment Suggestion
    if float(total_spent) < 20000:
        recs.append({
            'type': 'info',
            'icon': 'fas fa-coins',
            'title': 'Investment Opportunity',
            'text': 'You have a healthy surplus this month. Consider starting a low-cost Index Fund or SIP.'
        })

    # Fallback
    if not recs:
        recs.append({
            'type': 'success',
            'icon': 'fas fa-check-circle',
            'title': 'Healthy Spending',
            'text': 'Your spending patterns look stable. You are on track to save more than last month!'
        })
        
    return recs[:4] # Return top 4 recommendations
