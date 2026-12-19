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
if ! /usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
  echo 'Python 3.9+ at /usr/bin/python3 is required for the systemd service.' >&2
  exit 1
fi
SOURCE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEST=/opt/deuxmots
for asset in index.html about.html LICENSE style.css favicon.ico apple-touch-icon.png README.md THIRD_PARTY_NOTICES.md run.sh server.py src/main.js src/provider.js src/app.js src/deck.js src/dictionaries.generated.js; do
  if [ ! -f "$SOURCE/$asset" ]; then
    printf 'Incomplete package: missing %s\n' "$asset" >&2
    exit 1
  fi
done
install -d -m 755 "$DEST" "$DEST/src"
install -m 644 "$SOURCE/index.html" "$SOURCE/about.html" "$SOURCE/LICENSE" "$SOURCE/style.css" "$SOURCE/favicon.ico" "$SOURCE/apple-touch-icon.png" "$SOURCE/README.md" "$SOURCE/THIRD_PARTY_NOTICES.md" "$DEST/"
install -m 644 "$SOURCE"/src/*.js "$DEST/src/"
install -m 755 "$SOURCE/run.sh" "$DEST/run.sh"
install -m 644 "$SOURCE/server.py" "$DEST/server.py"
cat > /etc/systemd/system/deuxmots.service <<'UNIT'
[Unit]
Description=DeuxMots flashcard application
After=network.target

[Service]
Type=simple
DynamicUser=yes
WorkingDirectory=/opt/deuxmots
Environment=PATH=/usr/bin:/bin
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
