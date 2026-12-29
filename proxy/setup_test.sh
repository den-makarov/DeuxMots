#!/bin/sh
# Test setup.sh with real systemd. It installs a system service, so run it only on a throwaway computer.
set -eu
[ "${CI:-}" = true ] || { echo "This test is only for CI." >&2; exit 1; }
folder=$1
env=/etc/deuxmots-proxy/env
# Never contact Let's Encrypt or Amazon from a test.
echo "127.0.0.1 acme-staging-v02.api.letsencrypt.org route53.amazonaws.com" | sudo tee -a /etc/hosts >/dev/null

sudo sh "$folder/setup.sh"
[ "$(sudo stat -c '%a %U' $env)" = "600 root" ]
if sudo sh "$folder/setup.sh"; then echo "Accepted an empty form" >&2; exit 1; fi
sudo sed -i 's/^DEUXMOTS_DOMAIN=.*/DEUXMOTS_DOMAIN=words.example.org/; s/^DEUXMOTS_HOSTED_ZONE_ID=.*/DEUXMOTS_HOSTED_ZONE_ID=wrong/
	s/^AWS_ACCESS_KEY_ID=.*/AWS_ACCESS_KEY_ID=test/; s/^AWS_SECRET_ACCESS_KEY=.*/AWS_SECRET_ACCESS_KEY=a+b\/*c/' $env
if sudo sh "$folder/setup.sh"; then echo "Accepted a wrong zone" >&2; exit 1; fi
if systemctl is-enabled --quiet deuxmots-proxy 2>/dev/null; then echo "Installed with wrong settings" >&2; exit 1; fi
sudo sed -i 's/ZONE_ID=wrong/ZONE_ID=Z123TEST/' $env
sudo sh "$folder/setup.sh"
sudo sh "$folder/setup.sh" # An update works the same way.

systemctl is-enabled --quiet deuxmots-proxy
[ "$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' -H 'Host: words.example.org' http://127.0.0.1/account)" = "308 https://words.example.org/account" ]
sleep 7 # Longer than a restart, to notice a program that stops because it has no certificate yet.
[ "$(systemctl show -p NRestarts --value deuxmots-proxy)" = 0 ]
systemctl is-active deuxmots-proxy
# A new version that passes the check but does not start must not replace the working one.
bad=$(mktemp -d)
cp "$folder"/* "$bad/"
printf '#!/bin/sh\n[ "${1:-}" = -check ]\n' >"$bad/deuxmots-proxy"
if sudo sh "$bad/setup.sh"; then echo "Accepted a broken version" >&2; exit 1; fi
sleep 3
systemctl is-active deuxmots-proxy
cmp "$folder/deuxmots-proxy" /usr/local/lib/deuxmots-proxy/deuxmots-proxy
curl -s -o /dev/null -H 'Host: words.example.org' http://127.0.0.1/account

user=$(ps -o user= -p "$(systemctl show -p MainPID --value deuxmots-proxy)")
[ "$user" != root ]
if sudo journalctl -u deuxmots-proxy --no-pager | grep -F 'a+b/*c'; then echo "The log shows a secret" >&2; exit 1; fi
echo "setup.sh works"
