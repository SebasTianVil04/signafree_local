#!/bin/sh
set -eu

: "${ALERTMANAGER_WEBHOOK_URL:?ALERTMANAGER_WEBHOOK_URL must be set}"

awk -v replacement="$ALERTMANAGER_WEBHOOK_URL" '
  {
    line = $0
    token = "__ALERTMANAGER_WEBHOOK_URL__"
    while ((position = index(line, token)) > 0)
      line = substr(line, 1, position - 1) replacement substr(line, position + length(token))
    print line
  }
' /etc/alertmanager/alertmanager.yml.tmpl > /tmp/alertmanager.yml

exec "$@"
