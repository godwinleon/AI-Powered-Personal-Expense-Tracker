import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from django.db.models import Sum
from django.utils import timezone
from .models import Expense, Budget, Category
from .utils import predict_next_month, generate_recommendations

# Define Intent Training Data (Small but focused)
INTENT_DATA = [
    # GREETING
    ("hi", "GREETING"), ("hello", "GREETING"), ("hey", "GREETING"), ("who are you", "GREETING"),
    
    # SPENDING
    ("how much did i spend", "SPENDING"), ("total spending", "SPENDING"), 
    ("expenditure this month", "SPENDING"), ("monthly spend", "SPENDING"),
    ("what is my total", "SPENDING"), ("show my expenses", "SPENDING"),
    
    # BUDGET
    ("am i over budget", "BUDGET"), ("check my budget", "BUDGET"), 
    ("budget status", "BUDGET"), ("how much budget left", "BUDGET"),
    ("limit check", "BUDGET"), ("did i cross my limit", "BUDGET"),
    
    # ANOMALY
    ("any anomalies", "ANOMALY"), ("check for weird transactions", "ANOMALY"), 
    ("unusual activity", "ANOMALY"), ("any suspicious expenses", "ANOMALY"),
    ("find anomalies", "ANOMALY"), ("report on weird spending", "ANOMALY"),
    
    # PREDICTION
    ("predict next month", "PREDICTION"), ("future spending", "PREDICTION"), 
    ("how much will i spend next month", "PREDICTION"), ("forecast", "PREDICTION"),
    
    # TIPS
    ("give me some tips", "TIPS"), ("how to save money", "TIPS"), 
    ("financial advice", "TIPS"), ("saving suggestions", "TIPS"),
    ("recommendations", "TIPS"), ("advice for me", "TIPS")
]

class FinancialNLP:
    def __init__(self):
        self.texts = [item[0] for item in INTENT_DATA]
        self.labels = [item[1] for item in INTENT_DATA]
        self.vectorizer = TfidfVectorizer(stop_words='english', ngram_range=(1, 2))
        self.X = self.vectorizer.fit_transform(self.texts)

    def get_intent(self, query):
        query_vec = self.vectorizer.transform([query.lower()])
        similarities = cosine_similarity(query_vec, self.X).flatten()
        max_idx = np.argmax(similarities)
        
        if similarities[max_idx] < 0.2: # Confidence threshold
            return "UNKNOWN"
        return self.labels[max_idx]

def get_response(user, query):
    nlp = FinancialNLP()
    intent = nlp.get_intent(query)
    now = timezone.now()
    
    if intent == "GREETING":
        return "Hello! I'm your AI Expense Assistant. You can ask me about your spending, budget, anomalies, or predictions."

    elif intent == "SPENDING":
        total = Expense.objects.filter(user=user, date__month=now.month, date__year=now.year).aggregate(Sum('amount'))['amount__sum'] or 0
        return f"In {now.strftime('%B %Y')}, your total spending is ₹{float(total):.2f}."

    elif intent == "BUDGET":
        budgets = Budget.objects.filter(user=user, month=now.month, year=now.year)
        total_spent = float(Expense.objects.filter(user=user, date__month=now.month, date__year=now.year).aggregate(Sum('amount'))['amount__sum'] or 0)
        
        overall = budgets.filter(category=None).first()
        if overall:
            limit = float(overall.limit)
            usage = (total_spent / limit) * 100 if limit > 0 else 0
            return f"Your overall budget limit is ₹{limit}. You've used {usage:.1f}% of it so far."
        else:
            return "You haven't set an overall budget for this month yet. Use the 'Set Budget Plan' page to get started."

    elif intent == "ANOMALY":
        anomalies = Expense.objects.filter(user=user, is_anomaly=True, date__month=now.month).count()
        if anomalies > 0:
            return f"I've detected {anomalies} unusual transaction(s) this month that deviate from your normal patterns. Please review them in your history."
        return "Everything looks normal! I haven't detected any anomalous spending activity recently."

    elif intent == "PREDICTION":
        predicted = predict_next_month(user)
        if predicted > 0:
            return f"Based on your spending history, my AI model forecasts you will spend roughly ₹{predicted} next month."
        return "I need a bit more transaction history (at least 5 months) to give you an accurate prediction."

    elif intent == "TIPS":
        recs = generate_recommendations(user)
        if recs:
            top_rec = recs[0]
            return f"Here's a smart tip for you: {top_rec['text']}"
        return "Your spending habits look healthy! Keep tracking to see more personalized insights soon."

    return "I'm not sure I understand that. Try asking about your spending, budget, or anomalies!"
