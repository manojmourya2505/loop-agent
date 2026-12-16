#!/bin/sh
# Starts the agent for the app. Set LOOP_DATA=firestore in .env to use the app's data.
cd "$(dirname "$0")" || exit 1
set -a; . ./.env; set +a
exec .venv/bin/python -m uvicorn loop_agent.api:app --port 8765
