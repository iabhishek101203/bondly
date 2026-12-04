from django.urls import path
from . import views

urlpatterns = [
    path('',           views.room_list_create, name='room-list-create'),
    path('<int:pk>/',  views.room_detail,      name='room-detail'),
    path('<int:pk>/end/',  views.room_end,     name='room-end'),
    path('<int:pk>/sync/', views.room_sync,    name='room-sync'),
]
