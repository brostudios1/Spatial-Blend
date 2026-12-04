#!/usr/bin/env bash
# SpatialBlend Blender Host Launcher
#
# Launches Blender in headless background mode (or live GUI viewport with --gui)
# and connects outbound to your SpatialBlend relay_server.
#
# Usage:
#   ./start_host.sh
#   RELAY_URL=ws://192.168.1.50:8765 ROOM=my-room ./start_host.sh
#   ./start_host.sh --relay wss://relay.example.com --room design-review --gui
#   ./start_host.sh --file ./sculpt.blend --keep-scene

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BLENDER_BIN="${BLENDER_BIN:-blender}"
RELAY_URL="${RELAY_URL:-ws://127.0.0.1:8765}"
ROOM="${ROOM:-studio-1}"
HOST_NAME="${HOST_NAME:-BlenderHost}"
GUI_MODE=0
BLEND_FILE=""
EXTRA_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --relay)
      RELAY_URL="$2"
      shift 2
      ;;
    --room)
      ROOM="$2"
      shift 2
      ;;
    --name)
      HOST_NAME="$2"
      shift 2
      ;;
    --blender)
      BLENDER_BIN="$2"
      shift 2
      ;;
    --file)
      BLEND_FILE="$2"
      shift 2
      ;;
    --gui)
      GUI_MODE=1
      shift
      ;;
    --keep-scene)
      EXTRA_ARGS+=("--keep-scene")
      shift
      ;;
    --log-level)
      EXTRA_ARGS+=("--log-level" "$2")
      shift 2
      ;;
    -h|--help)
      echo "Usage: $0 [--relay URL] [--room NAME] [--name HOST_NAME] [--file PATH.blend] [--gui] [--keep-scene]"
      exit 0
      ;;
    *)
      EXTRA_ARGS+=("$1")
      shift
      ;;
  esac
done

if ! command -v "$BLENDER_BIN" >/dev/null 2>&1; then
  echo "Error: Blender executable '$BLENDER_BIN' not found in PATH." >&2
  echo "Install Blender 3.6+ / 4.x or set BLENDER_BIN=/path/to/blender." >&2
  exit 1
fi

CMD=("$BLENDER_BIN")
if [[ "$GUI_MODE" -eq 0 ]]; then
  CMD+=("--background")
fi
if [[ -n "$BLEND_FILE" ]]; then
  CMD+=("$BLEND_FILE")
fi
CMD+=(
  "--python" "${SCRIPT_DIR}/host_worker.py"
  "--"
  "--relay" "$RELAY_URL"
  "--room" "$ROOM"
  "--name" "$HOST_NAME"
)
if [[ ${#EXTRA_ARGS[@]} -gt 0 ]]; then
  CMD+=("${EXTRA_ARGS[@]}")
fi

echo "Starting SpatialBlend Blender Host..."
echo "  Blender : $BLENDER_BIN ($($BLENDER_BIN --version | head -n 1))"
echo "  Relay   : $RELAY_URL"
echo "  Room    : $ROOM"
echo "  Mode    : $([[ "$GUI_MODE" -eq 1 ]] && echo 'Live GUI Viewport' || echo 'Headless Background')"
echo

exec "${CMD[@]}"
