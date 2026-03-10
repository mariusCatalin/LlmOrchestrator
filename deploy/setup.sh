#!/bin/bash
# LLM Orchestrator — Pi Setup Script
# Run this on your Raspberry Pi 4B

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
RUN_USER="${SUDO_USER:-$USER}"
VENV_DIR="$APP_DIR/.venv"
SERVICE_NAME="llm-orchestrator"
SERVICE_TEMPLATE="$APP_DIR/deploy/llm-orchestrator.service"
SERVICE_RENDERED="/tmp/${SERVICE_NAME}.service"

if [ "$EUID" -eq 0 ]; then
    echo "Run this script as the target user, not as root. It will sudo when needed."
    exit 1
fi

echo "🧠 LLM Orchestrator — Setup"
echo "=============================="
echo "App dir:  $APP_DIR"
echo "Run user: $RUN_USER"

# 1. System packages
echo "[1/5] Installing system dependencies..."
sudo apt-get update -qq
sudo apt-get install -y python3 python3-pip python3-venv

# 2. Create virtual environment
echo "[2/5] Creating Python virtual environment..."
python3 -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"

# 3. Install Python dependencies
echo "[3/5] Installing Python packages..."
pip install --upgrade pip
pip install -r "$APP_DIR/backend/requirements.txt"

# 4. Copy .env template if not exists
if [ ! -f "$APP_DIR/backend/.env" ]; then
    echo "[4/5] Creating .env from template..."
    cp "$APP_DIR/backend/.env.example" "$APP_DIR/backend/.env"
    echo "    ⚠️  Edit $APP_DIR/backend/.env to add your API keys."
else
    echo "[4/5] .env already exists, skipping."
fi

# 5. Install systemd service
echo "[5/5] Installing systemd service..."
sed \
    -e "s#__APP_DIR__#$APP_DIR#g" \
    -e "s#__RUN_USER__#$RUN_USER#g" \
    "$SERVICE_TEMPLATE" > "$SERVICE_RENDERED"
sudo cp "$SERVICE_RENDERED" "/etc/systemd/system/${SERVICE_NAME}.service"
sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME"
sudo systemctl restart "$SERVICE_NAME"

echo ""
echo "✅ Setup complete!"
echo ""
echo "The server is running at: http://$(hostname -I | awk '{print $1}'):8080"
echo ""
echo "Useful commands:"
echo "  sudo systemctl status $SERVICE_NAME   # Check status"
echo "  sudo systemctl restart $SERVICE_NAME  # Restart"
echo "  sudo journalctl -u $SERVICE_NAME -f   # View logs"
echo ""
echo "Next steps:"
echo "  1. Edit $APP_DIR/backend/.env with your API keys"
echo "  2. Run 'codex login' and 'gemini auth login' for CLI auth"
echo "  3. Edit $APP_DIR/backend/config.yaml to configure providers"
echo "  4. Restart: sudo systemctl restart $SERVICE_NAME"
