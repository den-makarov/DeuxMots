# DeuxMots

DeuxMots is a minimal English–French flashcard application. It shows a word and its pronunciation, reveals its translation and pronunciation, and links to Oxford Learner’s Dictionaries for English prompts and Larousse for French prompts.

## Try it locally

The app has no runtime dependencies beyond Python 3 and has no build step:

```sh
make start
```

Open http://127.0.0.1:8000, then use `make stop` when finished. JavaScript modules require a web server; opening the HTML file directly may not work. `make tests` requires Node.js and npm. For linting, use Node.js 20.19+, 22.13+, or 24+ (ESLint does not support Node.js 21 or 23), run `npm ci` once, then `make lint`. See the distribution instructions below for deployment.

## Current scope

- English → French by default, with a French → English option.
- Cards are shuffled without replacement in memory; switching direction resets the deck. Reloading clears the session.
- Ten illustrative sample entries, including IPA transcriptions. These have not been independently reviewed for translation or pronunciation accuracy and are not a frequency-ranked dataset.
- No accounts, backend, database, persistent progress, or offline installation.

The intended vocabulary target remains 3,000 pairs, subject to finding a suitable redistributable source and reviewing licensing, attribution, translations, and pronunciations. Oxford links are searches; Larousse links point to selected French entries. Both require an internet connection. New entries need a reviewed `laroussePath` to show a French dictionary link. See [the application design plan](docs/application-design.md).

## Hosting

Serve the repository's static files over HTTPS on any static host. The application has been run on old-lenovo and verified in a browser on the local network. The systemd service has been installed and verified serving requests on the local network. No public provider or domain has been selected. Offline caching is not currently included.

## Make commands and distribution

- `make build` checks the build step (there is nothing to compile).
- `make tests` runs the Node.js unit tests.
- `make lint` checks JavaScript for common errors and basic style rules using ESLint.
- `make start` starts a background development server at `http://127.0.0.1:8000`; `make stop` stops that managed server. Override with `make start HOST=0.0.0.0 PORT=8080` to listen on a different interface or port. The PID and log are in `dist/`.
- `make package` creates `dist/deuxmots.tar.gz`; `make clean` stops the managed development server and removes `dist/`.

To run the package, extract it and run `./run.sh` from its `deuxmots` directory. It requires Python 3, listens on all interfaces on port 8000 by default, and runs in the foreground; override with, for example, `HOST=127.0.0.1 PORT=8080 ./run.sh`. Press Ctrl+C to stop it.

On a Linux system using systemd, run `sudo ./install.sh` from the extracted directory. It copies the application to `/opt/deuxmots` and registers `deuxmots.service`; it does not start or enable the service. Use `sudo systemctl start deuxmots`, `sudo systemctl stop deuxmots`, and `sudo systemctl status deuxmots` to manage it, or `sudo systemctl enable deuxmots` to start on boot. To change the host or port, use a systemd override (`sudo systemctl edit deuxmots`) with `[Service]` and `Environment=HOST=...` or `Environment=PORT=...`, then restart the service. Re-running the installer updates the files and unit; restart an already running service afterward. The installer replaces the application files and unit at those paths; back up local changes first.

The included Python server is intended for a trusted local network and does not provide HTTPS or authentication. Restrict access with the host firewall as appropriate; use a suitable HTTPS web server or reverse proxy for public access.
