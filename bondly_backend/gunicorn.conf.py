# Gunicorn configuration for Bondly backend
# Usage: gunicorn -c gunicorn.conf.py bondly_backend.wsgi:application

import multiprocessing
import os

# Server socket (Render injects $PORT)
bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
backlog = 2048

# Workers (bounded for free/small PaaS instances; override via WEB_CONCURRENCY)
_default_workers = 2 if os.environ.get("RENDER") else min(multiprocessing.cpu_count() * 2 + 1, 4)
workers = int(os.environ.get("WEB_CONCURRENCY", _default_workers))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
worker_class = "gthread"
timeout = 60
keepalive = 5

# Restart workers after this many requests (prevents memory leaks)
max_requests = 1000
max_requests_jitter = 100

# Logging
accesslog = "-"       # stdout
errorlog = "-"        # stderr
loglevel = os.environ.get("LOG_LEVEL", "info").lower()
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" %(D)sus'

# Process naming
proc_name = "bondly_backend"

# Daemonise
daemon = False

# Preload app (faster worker spawning)
preload_app = True
