#!/usr/bin/env bash
# macOS dan Linux: pasang agent dan jalankan tiap menit lewat cron.
set -euo pipefail
agent="$(cd "$(dirname "$0")" && pwd)/agent"
if [ ! -f "$agent/config.yaml" ]; then
  install -m 600 "$agent/config.example.yaml" "$agent/config.yaml"
  echo "Isi dulu $agent/config.yaml, lalu jalankan script ini lagi."; exit 0
fi
chmod 600 "$agent/config.yaml"
[ -x "$agent/.venv/bin/python" ] || python3 -m venv "$agent/.venv"
"$agent/.venv/bin/python" -m pip install -q -r "$agent/requirements.txt"
{ crontab -l 2>/dev/null | grep -v "# autologbook$" || true
  echo "* * * * * cd \"$agent\" && .venv/bin/python agent.py >/dev/null 2>&1 # autologbook"; } | crontab -
echo "Selesai. Agent berjalan tiap menit. Log: $agent/agent.log"
echo "Berhenti: crontab -e, lalu hapus baris yang berakhiran # autologbook"
