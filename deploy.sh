#!/usr/bin/env bash
# Linux counterpart of start_container.bat: pull the latest code, rebuild the image,
# and (re)start the container. Run on the server from the repo folder:
#   ./deploy.sh            # port 8006
#   ./deploy.sh 9000       # another host port
# Needs: docker, and a .env next to this script with the OCI credentials.
set -euo pipefail

NAME=interview-ai
IMAGE=interview-ai:latest
PORT="${1:-8006}"
cd "$(dirname "$0")"

DOCKER=docker
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; fi

[ -f .env ] || { echo "No .env here. Copy it from your machine first (it holds the OCI credentials)."; exit 1; }
chmod 600 .env

if [ -d .git ]; then
  echo "Pulling latest code ..."
  git pull --ff-only
fi

mkdir -p data
echo "Building $IMAGE ..."
$DOCKER build -t "$IMAGE" .

$DOCKER rm -f "$NAME" >/dev/null 2>&1 || true
echo "Starting $NAME on port $PORT ..."
# :Z relabels the data folder for SELinux (Oracle Linux) so the container can write the database.
$DOCKER run -d --name "$NAME" \
  -p "$PORT:8000" \
  --env-file .env \
  -v "$PWD/data:/app/data:Z" \
  --restart unless-stopped \
  "$IMAGE" >/dev/null

for _ in $(seq 1 30); do
  if curl -sf "http://127.0.0.1:$PORT/api/config" >/dev/null; then
    echo "Interview AI is running on port $PORT (dashboard: /#dashboard)"
    $DOCKER image prune -f >/dev/null  # drop the previous build's dangling image
    exit 0
  fi
  sleep 1
done
echo "The app did not respond within 30 seconds. Logs:"
$DOCKER logs --tail 40 "$NAME"
exit 1
