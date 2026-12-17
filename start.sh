#!/bin/bash

echo ""
echo "  ┌─────────────────────────────────────┐"
echo "  │       USE CASE DEMO - DEPLOY        │"
echo "  └─────────────────────────────────────┘"
echo ""

echo "[1/3] Freeing RAM..."
sudo systemctl stop gdm3 snapd ModemManager bluetooth 2>/dev/null
sudo systemctl stop ollama 2>/dev/null
pkill -f ollama 2>/dev/null
#pkill -f vscode-server 2>/dev/null   # disabled: kills VS Code terminal running this script
#pkill -f "server/node" 2>/dev/null   # disabled: VS Code server's node process
pkill -f gnome-software 2>/dev/null
pkill -f gnome-shell 2>/dev/null
pkill -f evolution-alarm 2>/dev/null
pkill -f evolution-data-server 2>/dev/null
pkill -f dockerd 2>/dev/null
pkill -f containerd 2>/dev/null
pkill -f packagekitd 2>/dev/null
pkill -f tracker-miner 2>/dev/null
pkill -f update-manager 2>/dev/null
pkill -f claude 2>/dev/null
pkill -f llama-server 2>/dev/null
sleep 3
sudo sysctl vm.drop_caches=3 2>/dev/null
echo "    RAM after cleanup:"
free -h | grep Mem
AVAIL=$(free -m | awk '/^Mem:/{print $7}')
if [ "$AVAIL" -lt 3000 ]; then
    echo "ERROR: Only ${AVAIL}MB available. Aborting."
    exit 1
fi
echo "    OK: ${AVAIL}MB available."

echo "[2/3] Setting max power mode..."
#sudo nvpmodel -m 0 2>/dev/null
sudo jetson_clocks 2>/dev/null

echo "[3/3] Starting web server (llama-server launched by FastAPI)..."
source ~/Fadhi/VLM_Projects/Use_Case_Demo/venv/bin/activate
cd ~/Fadhi/VLM_Projects/Use_Case_Demo
python main.py
