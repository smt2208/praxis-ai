#!/bin/bash
set -e  # Exit immediately on any error

echo "🚀 Starting deployment..."

echo "📦 Building new Docker image..."
docker build -t praxis-backend ./backend

echo "🛑 Stopping and removing old container..."
docker stop praxis-api-container || true
docker rm praxis-api-container || true

echo "▶️ Starting new container..."
# --restart unless-stopped ensures the container automatically starts on EC2 reboot
docker run -d \
  --restart unless-stopped \
  --name praxis-api-container \
  -p 8000:8000 \
  --env-file .env \
  praxis-backend

echo "🧹 Pruning unused Docker images..."
docker image prune -f

echo "⏳ Waiting for container to start..."
for attempt in {1..45}; do
  if docker exec praxis-api-container python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5)" 2>/dev/null; then
    echo "Backend is healthy."
    docker logs --tail 50 praxis-api-container
    exit 0
  fi
  sleep 2
done

echo "Backend health check failed."
docker logs --tail 50 praxis-api-container
exit 1
