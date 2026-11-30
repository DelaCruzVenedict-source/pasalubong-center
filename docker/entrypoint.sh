#!/bin/sh
# Runs every time the app container starts.
set -e

# Run a one-off command instead of the server, e.g.:  docker compose run --rm app python -m app.manage reset-admin
if [ "$#" -gt 0 ]; then
    exec "$@"
fi

# 1) create/upgrade tables and add first-run data. Safe to repeat: nothing is duplicated or overwritten.
python -m app.manage all

# 2) start the web server. ONE worker with several threads on purpose: the chat/login rate limiter
#    lives in memory, so all requests must be handled by the same process.
exec gunicorn "app:create_app()" \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers 1 --threads 8 --timeout 90 \
    --access-logfile -
