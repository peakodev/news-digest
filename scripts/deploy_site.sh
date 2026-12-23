#!/usr/bin/env bash
# Deploy site/dist to Cloudflare Workers, but only while Cloudflare Access guards the address.
# Needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID. SITE_DOMAIN adds an own domain, for example news.example.com.
set -euo pipefail
cd "$(dirname "$0")/../site"

name=$(sed -n 's/^ *"name": "\(.*\)",$/\1/p' wrangler.jsonc)
subdomain=$(curl -sS --fail-with-body --retry 3 -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/workers/subdomain" | jq -er .result.subdomain)
urls=("https://$name.$subdomain.workers.dev")
domain=()
if [ -n "${SITE_DOMAIN:-}" ]; then
  urls=("https://$SITE_DOMAIN" "${urls[@]}")
  domain=(--domain "$SITE_DOMAIN")
fi

# A stranger must be sent to the sign-in page, for the page itself and for the data, on every address.
guarded() {
  local url target
  for url in "${urls[@]/%//}" "${urls[@]/%//data/index.json}"; do
    target=$(curl -sS --max-time 20 -o /dev/null -w '%{redirect_url}' "$url") || return 1
    [[ $target =~ ^https://[a-z0-9-]+\.cloudflareaccess\.com/ ]] || return 1
  done
}

if ! guarded; then
  # An empty page creates the address, or takes the news off an address that lost its guard.
  empty=$(mktemp -d)
  echo '<!doctype html><meta charset="utf-8"><title>Брехунець</title><p>Сайт ще не відкрито.' > "$empty/index.html"
  npx wrangler deploy "${domain[@]}" --assets "$empty"
  # A new domain gets its certificate within minutes.
  for _ in $(seq 30); do
    guarded && break
    sleep 10
  done
  if ! guarded; then
    echo "::error::${urls[*]}: адреса не відповідає або її не захищено Cloudflare Access, тому новини не опубліковано. Увімкни захист (README, розділ «Сайт») і запусти workflow ще раз."
    exit 1
  fi
fi

npx wrangler deploy "${domain[@]}"
echo "Сайт оновлено: ${urls[0]}" >> "${GITHUB_STEP_SUMMARY:-/dev/stdout}"
