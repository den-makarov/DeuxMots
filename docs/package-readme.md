# DeuxMots test release

This package contains a static vocabulary application for a small local-network user trial. Its dictionary is the one selected when the package was built: public samples by default, or explicitly chosen alternative inputs. It requires Python 3.9+ and needs no npm installation or build step.

## Run

From the extracted `deuxmots` directory:

```sh
./run.sh
```

It listens on all network interfaces on port 8000. On another device on the same network, open `http://<server-address>:8000`. Override the address or port with `HOST=127.0.0.1 PORT=8080 ./run.sh`. Press Ctrl+C to stop it. Keep this server within a trusted network; it provides HTTP and has no authentication.

## Install as a systemd service

A Linux system with systemd and `/usr/bin/python3` version 3.9+ is required. The installer copies application files to `/opt/deuxmots` and writes `deuxmots.service`. It registers the service without starting or enabling it.

```sh
sudo ./install.sh
sudo systemctl start deuxmots
sudo systemctl status deuxmots
sudo journalctl -u deuxmots -n 30 --no-pager
```

Use `sudo systemctl stop deuxmots` to stop it. To start on boot, use `sudo systemctl enable deuxmots`. Adjust host or port with `sudo systemctl edit deuxmots`:

```ini
[Service]
Environment=HOST=0.0.0.0
Environment=PORT=8080
```

Then use `sudo systemctl daemon-reload` and `sudo systemctl restart deuxmots`.

## Update and verify

Keep the previous tarball for rollback. Stop the running service before replacing files, extract the new tarball into a fresh directory, run its installer, then start the service. Reload the app on a separate device and check group selection in both languages, reveal and next, and switching languages. The server sends no-store headers so reloads fetch updated assets. Existing open pages keep their current dictionary until reloaded.

For rollback, stop the service, re-extract the previous tarball into a fresh directory, run that package's installer, and start the service. Do not edit files directly under `/opt/deuxmots`; redeploy a new package instead.

## What testers should expect

Both languages offer groups that have eligible cards: English units and beginner French topics. The public samples are for demonstration; alternative vocabulary may still be draft content. Pronunciation appears when supplied. French cards use a supplied Larousse URL or a word lookup. Reloading resets practice; no account or saved progress exists. Browser pages do not send learning events to an analytics service. The HTTP server writes ordinary request logs, including client IP addresses, to the terminal or system journal.

For a problem report, record the displayed word reference (for example `EN:123`), language, selected group, the expected correction, and the browser/device used. Send feedback to the person organizing the trial; there is no in-app submission system.

Pronunciation source attribution and applicable data licences are included in `THIRD_PARTY_NOTICES.md` beside this file. The installer copies it to `/opt/deuxmots`, and the app links to it from the page footer.
