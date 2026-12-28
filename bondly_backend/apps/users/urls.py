from django.urls import path
from . import views

urlpatterns = [
    # Profile
    path('me/',                     views.me,                     name='user-me'),
    path('me/speaker-request/',     views.request_speaker_access, name='user-speaker-request'),
    path('<str:firebase_uid>/',     views.user_detail,            name='user-detail'),
    # Daily Rewards
    path('rewards/daily/status/',   views.reward_status,      name='daily-reward-status'),
    path('rewards/daily/claim/',    views.claim_daily_reward, name='daily-reward-claim'),
]
