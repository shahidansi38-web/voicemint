#!/usr/bin/env bash
# Isolated, fail-before-build deployment on the user's existing Docker VPS.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
export COMPOSE_PROJECT_NAME=voicemint
command -v docker >/dev/null || { echo "Docker not installed"; exit 1; }
docker compose version >/dev/null || { echo "Docker Compose v2 required"; exit 1; }
command -v python3 >/dev/null || { echo "Python3 required"; exit 1; }
avail_mb=$(awk '/MemAvailable:/ {printf "%d", $2/1024}' /proc/meminfo)
docker_root=$(docker info --format '{{.DockerRootDir}}')
free_mb=$(df -Pm "$docker_root" | awk 'NR==2 {print $4}')
cpus=$(getconf _NPROCESSORS_ONLN)
echo "Available RAM: ${avail_mb} MB | Docker storage free: ${free_mb} MB | CPUs: $cpus"
if (( avail_mb < 10240 || free_mb < 20480 || cpus < 4 )); then
  echo "STOP: Requires 10 GB available RAM, 20 GB free Docker storage, and 4 CPUs before starting the pilot on a shared host."
  echo "No containers have been started or changed. Choose a dedicated VPS or increase capacity."
  exit 2
fi
if [[ ! -f .env ]]; then
  python3 - <<'PY'
import secrets
with open(".env","x") as f:
    f.write("LAB_USERNAME=voicemint\nLAB_PASSWORD="+secrets.token_urlsafe(32)+"\nVOICE_PORT=18080\nLLM_MODEL=qwen2.5:3b\nWHISPER_MODEL=small.en\n")
PY
fi
chmod 600 .env
# Do not overwrite existing credentials. Validate configuration without printing secrets.
docker compose config --quiet
docker compose up -d --build || {
  echo "Build/start failed; stopping only VoiceMint containers."; docker compose stop || true; exit 3;
}
model=$(awk -F= '/^LLM_MODEL=/{print $2}' .env | head -n1 || true)
docker compose exec -T ollama ollama pull "${model:-qwen2.5:3b}" || {
  echo "Model download failed. Stopping VoiceMint."; docker compose stop || true; exit 3;
}
echo "Running model warm-up and audio round-trip. First download may take several minutes."
docker compose exec -T lab python /app/smoke.py || {
  echo "Smoke test failed. Stopping only VoiceMint containers. Inspect docker compose -p voicemint logs."
  docker compose stop || true
  exit 4
}
echo "PASS. Lab uses local port 18080 by default; connect by authenticated SSH tunnel."
echo "Credentials are stored in .env; do not paste the password into chat."
