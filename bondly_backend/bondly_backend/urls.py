"""
Bondly Backend — Root URL Configuration
All API routes under /api/
Admin at /admin/
"""

from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse


def health_check(request):
    """Simple health check endpoint for load balancer / uptime monitoring."""
    return JsonResponse({'status': 'ok', 'service': 'bondly-backend'})


urlpatterns = [
    # Health check
    path('', health_check),
    path('health/', health_check),

    # Django Admin
    path('admin/', admin.site.urls),

    # API v1
    path('api/users/',       include('apps.users.urls')),
    path('api/rooms/',       include('apps.rooms.urls')),
    path('api/calls/',       include('apps.calls.urls')),
    path('api/kyc/',         include('apps.kyc.urls')),
    path('api/payments/',    include('apps.payments.urls')),
    path('api/withdrawals/', include('apps.withdrawals.urls')),
    path('api/wallet/',     include('apps.wallet.urls')),
]
