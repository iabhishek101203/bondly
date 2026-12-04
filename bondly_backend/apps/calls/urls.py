from django.urls import path
from . import views

urlpatterns = [
    path('agora-token/',    views.get_agora_token, name='agora-token'),
    path('recent/',         views.recent_calls,    name='recent-calls'),
    path('<int:pk>/end/',   views.end_call,        name='call-end'),
]
