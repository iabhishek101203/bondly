from django.urls import path

from . import views

urlpatterns = [
    path('', views.wallet_detail, name='wallet-detail'),
    path('initialize/', views.initialize_wallet, name='wallet-initialize'),
    path('transactions/', views.transaction_history, name='wallet-transactions'),
    path('gifts/', views.send_gift, name='wallet-send-gift'),
]
