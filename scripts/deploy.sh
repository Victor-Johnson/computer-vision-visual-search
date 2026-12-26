#!/usr/bin/env bash
# Run from the VPS checkout, after fast-forwarding to the tested commit.
set -Eeuo pipefail
: "${DEPLOY_SHA:?DEPLOY_SHA is required}"
export PROXY_NETWORK="${PROXY_NETWORK:-proxy-network}"
export IMAGE_TAG="$DEPLOY_SHA"
PUBLIC_URL="${PUBLIC_URL:-https://visual-search.victorjohnson.dev}"
compose=(docker compose -f compose.yaml -f deploy/compose.npm.yaml)

# Fail before replacing a working app if the proxy network is missing.
docker network inspect "$PROXY_NETWORK" >/dev/null
"${compose[@]}" config --quiet
"${compose[@]}" build app
"${compose[@]}" --profile setup run --rm -T prepare </dev/null

previous=$("${compose[@]}" ps -aq app)
rollback_tag="rollback-$(date +%s)"
if [ -n "$previous" ]; then
  previous_image=$(docker inspect --format '{{.Image}}' "$previous")
  docker image tag "$previous_image" "visual-search:$rollback_tag"
fi

verify_public() {
  local body
  body=$(curl --fail --silent --show-error --connect-timeout 10 --max-time 20 \
    --retry 5 --retry-delay 3 --retry-all-errors "${PUBLIC_URL%/}/_stcore/health") || return 1
  [ "$body" = ok ]
}

rollback() {
  local status=$?
  trap - ERR
  "${compose[@]}" logs --tail=100 app || true
  if [ -n "$previous" ]; then
    echo "Deployment failed; restoring previous image $rollback_tag." >&2
    export IMAGE_TAG="$rollback_tag"
    if "${compose[@]}" up -d --no-build --wait --wait-timeout 120 app && verify_public; then
      echo 'Previous image restored and public health verified.' >&2
    else
      echo 'Rollback could not restore public health; manual intervention required.' >&2
    fi
  else
    echo 'First deployment failed; no previous image to restore.' >&2
  fi
  exit "$status"
}
trap rollback ERR
"${compose[@]}" up -d --no-build --wait --wait-timeout 120 app
verify_public
trap - ERR
"${compose[@]}" ps app
echo "Deployed $DEPLOY_SHA; container and public HTTPS health verified."
