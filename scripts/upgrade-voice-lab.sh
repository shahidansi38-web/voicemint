#!/usr/bin/env bash
# Update the existing VoiceMint lab only, retaining the validated model cache and package hotfix.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
CONTAINER=voicemint-lab-1
PROJECT=voicemint
docker inspect "$CONTAINER" --format '{{.State.Running}}' | grep -qx true || {
  echo "The existing VoiceMint lab must be running. No changes made."; exit 1;
}
docker inspect "$CONTAINER" --format '{{index .Config.Labels "com.docker.compose.project"}}' | grep -qx "$PROJECT" || {
  echo "Unexpected container ownership. No changes made."; exit 1;
}
AVAIL=$(awk '/MemAvailable:/ {print int($2/1024)}' /proc/meminfo)
if (( AVAIL < 4096 )); then echo "Insufficient free memory for frontend build. No changes made."; exit 2; fi
ROOT=$(docker info --format '{{.DockerRootDir}}')
FREE=$(df -Pm "$ROOT" | awk 'NR==2 {print $4}')
if (( FREE < 4096 )); then echo "Insufficient Docker disk reserve. No changes made."; exit 2; fi
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP="$(pwd)/.runtime-backups/$STAMP"
mkdir -p "$BACKUP"/newdist
UI_IMAGE="voicemint-ui:v0.3.0-$STAMP"
# Only the Node stage is built; existing Python / Torch / model layers are not rebuilt.
docker build --target ui -t "$UI_IMAGE" .
UI_CONTAINER=$(docker create "$UI_IMAGE")
trap 'docker rm -f "$UI_CONTAINER" >/dev/null 2>&1 || true' EXIT
docker cp "$UI_CONTAINER":/ui/dist/. "$BACKUP/newdist/"
test -s "$BACKUP/newdist/index.html"
test -s "$BACKUP/newdist/capture-worklet.js"
docker cp "$CONTAINER":/app/app "$BACKUP/"
docker cp "$CONTAINER":/app/frontend/dist "$BACKUP/"
rollback() {
  echo "Upgrade failed; restoring the previous application files."
  docker cp "$BACKUP/app/." "$CONTAINER":/app/app/ || true
  docker cp "$BACKUP/dist/." "$CONTAINER":/app/frontend/dist/ || true
  docker restart "$CONTAINER" >/dev/null || true
  echo "Backup: $BACKUP"
}
trap 'rollback; exit 3' ERR
docker cp backend/app/. "$CONTAINER":/app/app/
docker cp "$BACKUP/newdist/." "$CONTAINER":/app/frontend/dist/
docker restart "$CONTAINER" >/dev/null
READY=0
for i in $(seq 1 30); do
  if docker exec "$CONTAINER" python -c 'import json,urllib.request;d=json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/health",timeout=2));assert d["version"]=="0.3.0" and not d["telephone_enabled"];print(d)' 2>/dev/null; then
    READY=1; break
  fi
  sleep 1
done
if (( READY != 1 )); then rollback; exit 3; fi
trap - ERR
echo "VoiceMint v0.3.0 process is running. Existing speech model volume and resource caps retained."
echo "Backup: $BACKUP"
echo "No telephone calls enabled. Start the configured language model only when ready to test."
