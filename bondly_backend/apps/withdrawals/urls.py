from django.urls import path
from . import views

urlpatterns = [
    path('request/', views.request_withdrawal, name='withdrawal-request'),
    path('history/', views.withdrawal_history, name='withdrawal-history'),
]
