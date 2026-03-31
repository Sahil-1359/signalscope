#!/bin/bash
echo "Stopping SignalScope..."
docker compose down
echo "Done. Data is preserved in Docker volumes."
