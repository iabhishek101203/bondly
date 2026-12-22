"""
Bondly Backend - root URL configuration.
"""

from django.contrib import admin
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path


def health_check(request):
    try:
        connection.ensure_connection()
    except Exception:
        return JsonResponse(
            {
                'status': 'unhealthy',
                'service': 'bondly-backend',
                'database': 'unavailable',
            },
            status=503,
        )
    return JsonResponse(
        {'status': 'ok', 'service': 'bondly-backend', 'database': 'ok'}
    )


urlpatterns = [
    path('', health_check),
    path('health/', health_check),
    path('admin/', admin.site.urls),
    path('api/users/', include('apps.users.urls')),
    path('api/rooms/', include('apps.rooms.urls')),
    path('api/calls/', include('apps.calls.urls')),
    path('api/kyc/', include('apps.kyc.urls')),
    path('api/payments/', include('apps.payments.urls')),
    path('api/withdrawals/', include('apps.withdrawals.urls')),
    path('api/wallet/', include('apps.wallet.urls')),
]
