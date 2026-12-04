"""
WSGI config for bondly_backend project.
Used by Gunicorn: gunicorn bondly_backend.wsgi:application
"""

import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'bondly_backend.settings')
application = get_wsgi_application()
