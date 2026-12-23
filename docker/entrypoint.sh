#!/bin/sh
set -eu

: "${PORT:=8000}"
: "${WEB_CONCURRENCY:=3}"
: "${GUNICORN_THREADS:=2}"
: "${GUNICORN_TIMEOUT:=60}"

if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
  echo "==> Application des migrations de base de données"
  python manage.py migrate --noinput
fi

if [ "${RUN_COLLECTSTATIC:-1}" = "1" ]; then
  echo "==> Collecte des fichiers statiques"
  python manage.py collectstatic --noinput
fi

if [ "${RUN_SEED_CATALOG:-0}" = "1" ]; then
  echo "==> Préparation du catalogue (édition, catégories, nominés)"
  python manage.py seed_demo --catalog-only
fi

if [ -n "${DJANGO_SUPERUSER_EMAIL:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
  echo "==> Vérification du compte super admin"
  python manage.py createsuperuser --noinput || true
fi

echo "==> Démarrage de Gunicorn sur 0.0.0.0:${PORT}"
exec gunicorn otaku_awards.wsgi:application \
  --bind "0.0.0.0:${PORT}" \
  --workers "${WEB_CONCURRENCY}" \
  --threads "${GUNICORN_THREADS}" \
  --timeout "${GUNICORN_TIMEOUT}" \
  --access-logfile - \
  --error-logfile -
