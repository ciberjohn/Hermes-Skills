#!/bin/sh
# Creates .env (mode 600) with fresh random keys. Never overwrites, never prints a value.
set -eu
cd "$(dirname "$0")"
[ -e .env ] && { echo ".env already exists; left alone"; exit 0; }
umask 077
while IFS= read -r line; do
  case $line in
    CSRF_KEY=|APPROVAL_KEY=|AGENT_TOKEN=) printf '%s%s\n' "$line" "$(openssl rand -hex 32)" ;;
    *) printf '%s\n' "$line" ;;
  esac
done < .env.example > .env
echo ".env created"
