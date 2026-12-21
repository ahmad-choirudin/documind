#!/usr/bin/env bash
# Runs once when a new Codespace is created.
set -e
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  SECRET=$(python -c 'import secrets; print(secrets.token_urlsafe(50))')
  PW=$(python -c 'import secrets; print(secrets.token_hex(16))')
  sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=${SECRET}|" .env
  sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${PW}|" .env
fi

docker compose up -d db redis

cd backend
python -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
python manage.py migrate
echo "Ready. Run: cd backend && source .venv/bin/activate && python manage.py runserver"
