from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

app_name = 'tracker'

urlpatterns = [
    path('', views.home, name='home'),
    path('register/', views.register, name='register'),
    path('login/', auth_views.LoginView.as_view(template_name='tracker/login.html'), name='login'),
    path('logout/', views.logout_user, name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('expense/add/', views.add_expense, name='add_expense'),
    path('expense/list/', views.expense_list, name='expense_list'),
    path('expense/delete/<int:pk>/', views.delete_expense, name='delete_expense'),
    path('expense/upload/', views.upload_csv, name='upload_csv'),
    path('expense/upload_receipt/', views.upload_receipt, name='upload_receipt'),
    path('budgets/', views.budget_list, name='budget_list'),
    path('budgets/add/', views.add_budget, name='add_budget'),
    path('budgets/delete/<int:pk>/', views.delete_budget, name='delete_budget'),

    path('analysis/', views.analysis, name='analysis'),
    path('reports/', views.reports, name='reports'),
    path('profile/', views.profile, name='profile'),
    path('chat/', views.chat_reply, name='chat_reply'),
]
