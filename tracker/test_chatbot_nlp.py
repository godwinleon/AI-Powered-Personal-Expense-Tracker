import os
import django
import sys

# Set up Django environment
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from tracker.chat_logic import FinancialNLP, get_response
from tracker.models import User

def test_nlp():
    nlp = FinancialNLP()
    test_queries = [
        "How much did I spend this month?",
        "Am I over my budget?",
        "Check for anomalies",
        "What will I spend next month?",
        "Give me some financial tips",
        "Hello there!",
        "Can you help me save money?"
    ]
    
    print("Testing Intent Detection:")
    for query in test_queries:
        intent = nlp.get_intent(query)
        print(f"  Query: '{query}' -> Intent: {intent}")

def test_responses():
    user = User.objects.first()
    if not user:
        print("No user found in DB. Skipping response test.")
        return
    
    print("\nTesting Response Generation:")
    queries = [
        "Total spending",
        "Budget status",
        "Are there any anomalies?",
        "Future prediction",
        "Saving tips"
    ]
    for query in queries:
        response = get_response(user, query)
        print(f"  Q: '{query}'\n  A: {response}\n")

if __name__ == "__main__":
    test_nlp()
    # test_responses() # Requires DB state, let's just test NLP for now
    
    # Actually, let's try test_responses if possible
    try:
        test_responses()
    except Exception as e:
        print(f"  Response test failed (likely DB issue): {e}")
