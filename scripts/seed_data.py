import os
import django
import random
from datetime import datetime, timedelta

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from tracker.models import User, Category, Expense, Budget

def seed():
    # Categories
    categories = ['Food', 'Travel', 'Shopping', 'Bills', 'Entertainment', 'Others']
    cat_objs = []
    for cat in categories:
        c, _ = Category.objects.get_or_create(name=cat)
        cat_objs.append(c)
    
    # Admin User
    admin, created = User.objects.get_or_create(username='admin', defaults={
        'email': 'admin@example.com',
        'role': 'ADMIN',
        'is_staff': True,
        'is_superuser': True
    })
    if created:
        admin.set_password('admin123')
        admin.save()
        print("Admin created: admin/admin123")

    # Regular User
    user, created = User.objects.get_or_create(username='testuser', defaults={
        'email': 'user@example.com',
        'role': 'USER'
    })
    if created:
        user.set_password('user123')
        user.save()
        print("User created: testuser/user123")

    # Generate Expenses for the last 30 days
    if Expense.objects.filter(user=user).count() == 0:
        now = datetime.now()
        for i in range(30):
            date = (now - timedelta(days=i)).date()
            # 2-3 expenses per day
            for _ in range(random.randint(1, 3)):
                Expense.objects.create(
                    user=user,
                    category=random.choice(cat_objs),
                    amount=random.randint(50, 2000),
                    description=f"Transaction {i}",
                    date=date
                )
        print("Expenses generated for testuser.")

    # Budget
    Budget.objects.get_or_create(
        user=user,
        category=cat_objs[0],
        month=datetime.now().month,
        year=datetime.now().year,
        defaults={'limit': 10000}
    )

if __name__ == '__main__':
    seed()
