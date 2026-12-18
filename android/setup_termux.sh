#!/data/data/com.termux/files/usr/bin/bash
# Ink2Excel On-Device Android Setup Script for Termux
# Enables running the entire Ink2Excel OCR engine directly inside Android!

echo "=========================================================="
echo "  Ink2Excel - Android On-Device Setup (Termux)"
echo "=========================================================="

echo "[1/4] Updating Termux packages..."
pkg update -y && pkg upgrade -y

echo "[2/4] Installing Python, clang, and dependencies..."
pkg install -y python python-pip clang libjpeg-turbo libpng libxml2 libxslt git

echo "[3/4] Installing Python libraries..."
pip install --upgrade pip
pip install numpy pillow openpyxl qrcode

echo "[4/4] Starting Ink2Excel Mobile Server..."
echo "Open your phone's browser and go to: http://127.0.0.1:8080"
python -m ink2excel.server.mobile_server --port 8080
