#!/usr/bin/env bash
# Keep existing speech keys, models, and images. Patch just the provider router.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
C=voicemint-lab-1
test "$(docker inspect "$C" --format '{{.State.Running}} {{index .Config.Labels "com.docker.compose.project"}}')" = "true voicemint"
docker exec "$C" python -c 'import json,urllib.request; h=json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/health",timeout=5)); assert h["llm_model"].startswith("gemini") and h["speech_models"]["engine"]=="deepgram" and not h["telephone_enabled"]'
BACKUP=".runtime-backups/fast-routing-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP"
for f in providers.py main.py; do docker cp "$C:/app/app/$f" "$BACKUP/$f"; done
rollback(){
  trap - ERR
  echo "Restoring previous VoiceMint router."
  for f in providers.py main.py; do docker cp "$BACKUP/$f" "$C:/app/app/$f"; done
  docker restart "$C" >/dev/null
}
trap 'rollback; exit 3' ERR
for f in providers.py main.py; do docker cp "backend/app/$f" "$C:/app/app/$f"; done
docker restart "$C" >/dev/null
for i in $(seq 1 20); do
  if docker exec "$C" python -c 'import json,urllib.request; h=json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/health",timeout=3)); assert h["version"]=="0.4.1" and h["speech_models"]["engine"]=="deepgram" and h["llm_model"].startswith("gemini") and not h["telephone_enabled"]; print(h)' 2>/dev/null; then
    trap - ERR
    echo "VoiceMint 0.4.1 activated. Existing providers and Deepgram keys unchanged."
    echo "Backup: $BACKUP"
    exit 0
  fi
  sleep 2
done
rollback
exit 1
