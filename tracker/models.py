from django.db import models
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):
    ROLE_CHOICES = (
        ('ADMIN', 'Admin'),
        ('USER', 'Registered User'),
        ('ANALYST', 'Financial Analyst'),
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='USER')
    profile_pic = models.ImageField(upload_to='profiles/', null=True, blank=True)

    def __str__(self):
        return f"{self.username} ({self.role})"

class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name

class Expense(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='expenses')
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, related_name='expenses')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.TextField()
    date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_anomaly = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.user.username} - {self.category.name if self.category else 'Uncategorized'} - {self.amount}"

class Budget(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='budgets')
    category = models.ForeignKey(Category, on_delete=models.CASCADE, null=True, blank=True)
    limit = models.DecimalField(max_digits=12, decimal_places=2)
    month = models.IntegerField()
    year = models.IntegerField()

    class Meta:
        unique_together = ('user', 'category', 'month', 'year')

    def get_month_display(self):
        import calendar
        return calendar.month_name[self.month]

    def __str__(self):
        cat_name = self.category.name if self.category else "Overall"
        return f"{self.user.username} - {cat_name} Budget - {self.limit}"

class Anomaly(models.Model):
    expense = models.OneToOneField(Expense, on_delete=models.CASCADE, related_name='anomaly_details')
    score = models.FloatField()
    reason = models.CharField(max_length=255)
    detected_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Anomaly in {self.expense.id} - Score: {self.score}"

class ChatHistory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.TextField()
    response = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Chat with {self.user.username} at {self.timestamp}"
