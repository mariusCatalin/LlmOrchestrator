#!/bin/bash
# LLM Orchestrator — Pi Setup Script
# Run this on your Raspberry Pi 4B

set -e

APP_DIR="/home/pi/LlmOrchestrator"
VENV_DIR="$APP_DIR/.venv"

echo "🧠 LLM Orchestrator — Setup"
echo "=============================="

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
sudo cp "$APP_DIR/deploy/llm-orchestrator.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable llm-orchestrator
sudo systemctl start llm-orchestrator

echo ""
echo "✅ Setup complete!"
echo ""
echo "The server is running at: http://$(hostname -I | awk '{print $1}'):8080"
echo ""
echo "Useful commands:"
echo "  sudo systemctl status llm-orchestrator   # Check status"
echo "  sudo systemctl restart llm-orchestrator   # Restart"
echo "  sudo journalctl -u llm-orchestrator -f    # View logs"
echo ""
echo "Next steps:"
echo "  1. Edit $APP_DIR/backend/.env with your API keys"
echo "  2. Run 'codex login' and 'gemini auth login' for CLI auth"
echo "  3. Edit $APP_DIR/backend/config.yaml to configure providers"
echo "  4. Restart: sudo systemctl restart llm-orchestrator"
