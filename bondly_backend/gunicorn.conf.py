# Gunicorn configuration for Bondly backend
# Usage: gunicorn -c gunicorn.conf.py bondly_backend.wsgi:application

import multiprocessing

# Server socket
bind = "0.0.0.0:8000"
backlog = 2048

# Workers
workers = multiprocessing.cpu_count() * 2 + 1
worker_class = "sync"
worker_connections = 1000
timeout = 60
keepalive = 5

# Restart workers after this many requests (prevents memory leaks)
max_requests = 1000
max_requests_jitter = 100

# Logging
accesslog = "-"       # stdout
errorlog  = "-"       # stderr
loglevel  = "info"
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" %(D)sus'

# Process naming
proc_name = "bondly_backend"

# Daemonise (set True for background; False when using systemd)
daemon = False

# Preload app (faster worker spawning)
preload_app = True
