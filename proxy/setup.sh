#!/bin/sh
# Install or update the HTTPS proxy. Run on the server with: sudo sh setup.sh
set -eu
umask 077
cd "$(dirname "$0")"
config=/etc/deuxmots-proxy
program=/usr/local/lib/deuxmots-proxy
unit=/etc/systemd/system/deuxmots-proxy.service

[ "$(id -u)" = 0 ] || { echo "Run this with sudo." >&2; exit 1; }
mkdir -p "$config" "$program"
chmod 755 "$config" "$program"
if [ ! -e "$config/env" ]; then
	cp env.example "$config/env"
	echo "Created $config/env. Fill it in with: sudo nano $config/env"
	echo "Then run this script again."
	exit 0
fi
chown root:root "$config/env"
chmod 600 "$config/env"
if grep -Evq '^(#.*|[A-Z0-9_]+=[^[:space:]"'\'']+)?$' "$config/env"; then
	echo "Every line in $config/env must be NAME=value, filled in, without spaces or quotes." >&2
	exit 1
fi

# Check the new program and settings before replacing anything.
chmod 755 deuxmots-proxy
# The subshell keeps the AWS key out of command lines, which other users can see.
(
	while IFS= read -r line || [ -n "$line" ]; do
		case $line in '' | '#'*) ;; *) export "$line" ;; esac
	done <"$config/env"
	exec ./deuxmots-proxy -check
) || {
	echo "Nothing was changed. Correct $config/env and run this script again." >&2
	exit 1
}
# Keep the working version until the new one has started. Any early end of this script returns it.
old=$(mktemp -d)
started=
finish() {
	status=$?
	trap - EXIT
	trap '' HUP INT TERM
	set +e
	if [ -z "$started" ] && [ -e "$old/unit" ]; then
		install -m 755 "$old/program" "$program/deuxmots-proxy.new" &&
			mv "$program/deuxmots-proxy.new" "$program/deuxmots-proxy" &&
			install -m 644 "$old/unit" "$unit" &&
			echo "The previous version is back. Changes in $config/env were kept." >&2
		systemctl daemon-reload
		systemctl restart deuxmots-proxy
	fi
	rm -rf "$old"
	exit "$status"
}
trap finish EXIT
trap 'exit 1' HUP INT TERM
if [ -e "$program/deuxmots-proxy" ] && [ -e "$unit" ]; then
	cp -p "$program/deuxmots-proxy" "$old/program"
	cp -p "$unit" "$old/unit"
fi
install -m 755 deuxmots-proxy "$program/deuxmots-proxy.new"
mv "$program/deuxmots-proxy.new" "$program/deuxmots-proxy"
install -m 644 deuxmots-proxy.service "$unit"
systemctl daemon-reload
systemctl enable --quiet deuxmots-proxy
systemctl restart deuxmots-proxy || true # Checked below.
sleep 3 # A wrong port or a missing permission shows up at once.
if ! systemctl is-active --quiet deuxmots-proxy; then
	journalctl -u deuxmots-proxy -n 15 --no-pager >&2 || true
	echo "The proxy did not start." >&2
	echo "Programs that use its ports 80 and 443, if any:" >&2
	ss -Hltnp '( sport = :80 or sport = :443 )' >&2 || true
	exit 1
fi
started=yes
echo "The proxy is running. Watch the certificate request with: sudo journalctl -fu deuxmots-proxy"
