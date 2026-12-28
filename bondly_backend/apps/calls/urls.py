from django.urls import path
from . import views

urlpatterns = [
    path('agora-token/', views.get_agora_token, name='agora-token'),
    path(
        'agora-notifications/',
        views.agora_notifications,
        name='agora-notifications',
    ),
    path('recent/', views.recent_calls, name='recent-calls'),
    path('<int:pk>/join/', views.join_call, name='call-join'),
    path('<int:pk>/connect/', views.connect_call, name='call-connect'),
    path('<int:pk>/end/', views.end_call, name='call-end'),
]
