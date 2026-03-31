#!/bin/bash
echo "Starting SignalScope backend stack..."
echo "Make sure Ollama is running: ollama serve"
echo ""
docker compose up --build -d
echo ""
echo "SignalScope is starting. Check status:"
echo "  docker compose ps"
echo "  docker compose logs -f backend"
echo ""
echo "Backend API: http://localhost:8000"
echo "Health check: http://localhost:8000/health"
