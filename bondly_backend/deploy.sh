#!/usr/bin/env bash
# deploy.sh — run on the EC2 instance to deploy / update the backend
# Usage: bash deploy.sh
set -euo pipefail

BACKEND_DIR="/home/ubuntu/bondly_backend"
VENV="$BACKEND_DIR/venv"
PYTHON="$VENV/bin/python"
PIP="$VENV/bin/pip"

echo "==> Pulling latest code..."
cd "$BACKEND_DIR"
git pull origin main

echo "==> Activating virtualenv..."
if [ ! -d "$VENV" ]; then
  python3 -m venv "$VENV"
  echo "    virtualenv created."
fi

echo "==> Installing / upgrading dependencies..."
"$PIP" install --upgrade pip
"$PIP" install -r requirements.txt

echo "==> Running Django checks..."
"$PYTHON" manage.py check --deploy

echo "==> Applying migrations..."
"$PYTHON" manage.py migrate --noinput

echo "==> Collecting static files..."
"$PYTHON" manage.py collectstatic --noinput

echo "==> Reloading Gunicorn..."
sudo systemctl reload bondly || sudo systemctl restart bondly

echo "==> Deploy complete. Checking status..."
sudo systemctl status bondly --no-pager -l | head -20
