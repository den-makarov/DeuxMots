#!/bin/sh
# Install the current package into /opt and register a systemd service.
set -eu
if [ "$(id -u)" -ne 0 ]; then
  echo 'Run as root, for example: sudo ./install.sh' >&2
  exit 1
fi
if ! command -v systemctl >/dev/null 2>&1 || [ ! -d /run/systemd/system ]; then
  echo 'This installer requires a running systemd system.' >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Python 3 is required.' >&2
  exit 1
fi
SOURCE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEST=/opt/deuxmots
mkdir -p "$DEST/src"
install -m 644 "$SOURCE/index.html" "$SOURCE/style.css" "$SOURCE/favicon.ico" "$SOURCE/README.md" "$DEST/"
install -m 644 "$SOURCE"/src/*.js "$DEST/src/"
install -m 755 "$SOURCE/run.sh" "$DEST/run.sh"
cat > /etc/systemd/system/deuxmots.service <<'UNIT'
[Unit]
Description=DeuxMots flashcard application
After=network.target

[Service]
Type=simple
DynamicUser=yes
WorkingDirectory=/opt/deuxmots
Environment=HOST=0.0.0.0
Environment=PORT=8000
ExecStart=/opt/deuxmots/run.sh
Restart=on-failure
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
printf '%s\n' 'Installed. Start with: sudo systemctl start deuxmots' 'Enable at boot with: sudo systemctl enable deuxmots' 'After updating an existing installation, restart it with: sudo systemctl restart deuxmots'
