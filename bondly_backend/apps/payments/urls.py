from django.urls import path
from . import views

urlpatterns = [
    path('create-order/', views.create_order,      name='payment-create-order'),
    path('verify/',       views.verify_payment,    name='payment-verify'),
    path('cancel/',       views.cancel_payment,    name='payment-cancel'),
    path('webhook/',      views.razorpay_webhook,  name='payment-webhook'),
    path('history/',      views.payment_history,   name='payment-history'),
]
