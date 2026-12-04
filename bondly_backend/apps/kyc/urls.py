from django.urls import path
from . import views

urlpatterns = [
    path('submit/', views.submit_kyc,  name='kyc-submit'),
    path('status/', views.kyc_status,  name='kyc-status'),
]
