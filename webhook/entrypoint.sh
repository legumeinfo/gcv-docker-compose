#!/bin/sh
# Starts webhook only with a secret: an empty one would accept a request signed with no
# key. The secret is taken without the newline a file usually ends with.
set -eu
file=/run/secrets/github_webhook_secret
secret=$(cat "$file" 2>/dev/null) || true
if [ -z "$secret" ]; then
  echo "gcv-webhook: $file is missing or empty" >&2
  exit 1
fi
umask 077
printf %s "$secret" > /run/gcv-webhook-secret
exec webhook -hooks /etc/gcv-webhook/hooks.yaml -template -verbose "$@"
