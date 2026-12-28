.PHONY: build clean tests lint start stop package check

PORT ?= 8000
HOST ?= 127.0.0.1
PYTHON ?= python3
DICTIONARY_DIR ?= data/samples
ENGLISH_CSV ?= $(DICTIONARY_DIR)/english-terms.csv
FRENCH_CSV ?= $(DICTIONARY_DIR)/french-candidates.csv

# Convert editable CSV dictionaries into a portable browser module.
build:
	$(PYTHON) scripts/build_about.py
	$(PYTHON) scripts/build_dictionary.py --english-csv "$(ENGLISH_CSV)" --french-csv "$(FRENCH_CSV)"

tests: build
	npm test
	$(PYTHON) -m unittest discover -s tests -p "test_*.py"

lint:
	npm run lint

start: build
	$(PYTHON) scripts/dev-server.py start --host "$(HOST)" --port "$(PORT)"

stop:
	$(PYTHON) scripts/dev-server.py stop

package: build
	@rm -rf dist/deuxmots
	@mkdir -p dist/deuxmots
	@cp index.html about.html LICENSE style.css favicon.ico apple-touch-icon.png dist/deuxmots/
	@cp docs/package-readme.md dist/deuxmots/README.md
	@cp THIRD_PARTY_NOTICES.md dist/deuxmots/
	@mkdir -p dist/deuxmots/src
	@cp src/*.js dist/deuxmots/src/
	@cp scripts/run.sh scripts/install.sh dist/deuxmots/
	@cp scripts/server.py dist/deuxmots/server.py
	@chmod +x dist/deuxmots/run.sh dist/deuxmots/install.sh
	@COPYFILE_DISABLE=1 tar --no-xattrs --no-acls -czf dist/deuxmots.tar.gz -C dist deuxmots
	@echo "Created dist/deuxmots.tar.gz"

clean: stop
	@rm -rf dist
	@rm -f src/dictionaries.generated.js about.html

check: tests lint package
	$(PYTHON) scripts/check_package.py dist/deuxmots.tar.gz

# Go server for the private LAN deployment. The static app and samples do not need Go.
SERVER := dist/deuxmots-server
.PHONY: server server-check
server:
	@mkdir -p dist
	cd server && go build -trimpath -o ../$(SERVER) .

server-check: server
	@test -z "$$(gofmt -l server)" || { echo "Run gofmt -w server" >&2; exit 1; }
	cd server && go vet ./... && go test -race ./...
	$(PYTHON) scripts/check_server_parity.py $(SERVER)
	DEUXMOTS_SERVER=$(abspath $(SERVER)) $(PYTHON) -m unittest tests/test_accounts_install.py

# Try accounts on this computer with sample words and a made-up Google. Invite invited@example.org first.
ACCOUNTS_DB ?= data/local/accounts-demo/users.sqlite
DEMO_GROUPS ?= data/samples/demo-groups.txt
.PHONY: accounts-demo
accounts-demo: server
	@test -f "$(RELEASES)/current" || { echo "Run make dictionary-import dictionary-publish first." >&2; exit 1; }
	@mkdir -p dist && cd server && go build -o ../dist/fake-google ./cmd/fake-google
	@$(SERVER) admin --db "$(ACCOUNTS_DB)" invite invited@example.org 2>/dev/null || true
	@echo "Open http://localhost:$(PORT) and sign in as Invited Learner. The other two people are refused on purpose. Stop with Ctrl+C."
	@dist/fake-google & fake=$$!; trap 'kill $$fake 2>/dev/null' EXIT; trap 'exit 0' INT TERM; \
	DEUXMOTS_BASE_URL=http://localhost:$(PORT) DEUXMOTS_TEST_ISSUER=http://127.0.0.1:8099 \
	DEUXMOTS_GOOGLE_CLIENT_ID=demo DEUXMOTS_GOOGLE_CLIENT_SECRET=demo \
	$(SERVER) --releases "$(RELEASES)" --port "$(PORT)" --accounts-db "$(ACCOUNTS_DB)" --demo-groups "$(DEMO_GROUPS)"

# Explicit staging profile; these do not change the installed service or static defaults.
COLLECTION ?= samples
CURATED_DB ?= data/local/curated.sqlite
RELEASES ?= data/local/releases
# Reviewed card IDs that a new release may remove or reword, separated by spaces.
ACCEPT_CARDS ?=

.PHONY: dictionary-import dictionary-audit dictionary-diff dictionary-sync dictionary-publish api-start

dictionary-import dictionary-audit dictionary-diff dictionary-sync dictionary-publish:
	$(PYTHON) scripts/dictionary.py $(patsubst dictionary-%,%,$@) --collection "$(COLLECTION)" --data-dir "$(DICTIONARY_DIR)" --db "$(CURATED_DB)" --releases "$(RELEASES)" --accept-cards $(ACCEPT_CARDS)

api-start:
	$(PYTHON) scripts/api_server.py --releases "$(RELEASES)" --host "$(HOST)" --port "$(PORT)"

# HTTPS proxy for the server. See docs/https-setup.md.
PROXY := dist/deuxmots-proxy
.PHONY: proxy proxy-check send-proxy
proxy:
	@rm -rf $(PROXY) && mkdir -p $(PROXY)
	cd proxy && GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -o ../$(PROXY)/deuxmots-proxy .
	@cp proxy/setup.sh proxy/env.example proxy/deuxmots-proxy.service $(PROXY)/

proxy-check: proxy
	@test -z "$$(gofmt -l proxy)" || { echo "Run gofmt -w proxy" >&2; exit 1; }
	cd proxy && go vet ./... && go test -race ./...

send-proxy: proxy
	@test "$(origin TARGET)" = "command line" && test -n "$$TARGET" || { echo "Usage: make send-proxy TARGET=user@server" >&2; exit 1; }
	COPYFILE_DISABLE=1 tar -C dist -cf - deuxmots-proxy | ssh -T -- "$$TARGET" 'umask 077 && rm -rf ~/deuxmots-proxy && tar -C ~ -xf -'
	@echo "Now run on the server: sudo sh ~/deuxmots-proxy/setup.sh"

# Keep one checked copy of the newest user backup on this computer.
USER_BACKUP := data/local/backups/users-latest.sqlite
.PHONY: fetch-user-backup
fetch-user-backup: server
	@test "$(origin TARGET)" = "command line" && test -n "$$TARGET" || { echo "Usage: make fetch-user-backup TARGET=user@server" >&2; exit 1; }
	@mkdir -p $(dir $(USER_BACKUP)) && umask 077 && \
	ssh -T -- "$$TARGET" 'cd ~/.local/share/deuxmots/backups && cat "$$(ls users-*.sqlite | tail -n 1)"' > "$(USER_BACKUP).new" && \
	$(SERVER) admin --db unused verify-backup "$(USER_BACKUP).new" && mv "$(USER_BACKUP).new" "$(USER_BACKUP)" || \
	{ rm -f "$(USER_BACKUP).new"; echo "No copy was saved. The previous one is unchanged." >&2; exit 1; }

# The private API workflow is opt-in. Supply the SSH destination on each deploy.
PRIVATE_ROOT := data/local/private-migration
PRIVATE_RELEASES := $(PRIVATE_ROOT)/releases

.PHONY: build-private deploy
build-private: check server-check
	@test -f "$(PRIVATE_ROOT)/curated.sqlite" || { echo "Import the private collection first (docs/dictionary-workflow.md)." >&2; exit 1; }
	$(PYTHON) scripts/dictionary.py publish --collection private --data-dir data/private --db "$(PRIVATE_ROOT)/curated.sqlite" --releases "$(PRIVATE_RELEASES)" --accept-cards $(ACCEPT_CARDS)
	$(PYTHON) scripts/package_api.py --collection private --releases "$(PRIVATE_RELEASES)"

deploy:
	@test "$(origin TARGET)" = "command line" && test -n "$$TARGET" || { echo "Usage: make deploy TARGET=user@server" >&2; exit 1; }
	@test -f "$(PRIVATE_ROOT)/deuxmots-api.pyz" || { echo "Run make build-private first." >&2; exit 1; }
	$(PYTHON) scripts/package_api.py --collection private --releases "$(PRIVATE_RELEASES)" --deploy-built --target "$$TARGET" $(if $(ACCOUNTS),--accounts $(ACCOUNTS))

.PHONY: build-review review review-verified
build-review:
	$(PYTHON) scripts/review_preview.py

# Same preview with the source-checked values.
review-verified:
	$(PYTHON) scripts/review_preview.py --verified
	$(PYTHON) scripts/api_server.py --releases data/local/review-preview/releases --host 127.0.0.1 --port "$(PORT)"

review: build-review
	$(PYTHON) scripts/api_server.py --releases data/local/review-preview/releases --host 127.0.0.1 --port "$(PORT)"

# Explicit opt-in LAN build with the source-checked private levels.
ENRICHED_RELEASES := data/local/private-enriched/releases
.PHONY: build-enriched deploy-enriched
build-enriched: check server-check
	$(PYTHON) scripts/review_preview.py --lan --verified --accept-cards $(ACCEPT_CARDS)
	$(PYTHON) scripts/package_api.py --collection private --releases "$(ENRICHED_RELEASES)"

deploy-enriched:
	@test "$(origin TARGET)" = "command line" && test -n "$$TARGET" || { echo "Specify TARGET=user@server" >&2; exit 1; }
	$(PYTHON) scripts/package_api.py --collection private --releases "$(ENRICHED_RELEASES)" --deploy-built --target "$$TARGET" --port "$(PORT)" $(if $(ACCOUNTS),--accounts $(ACCOUNTS))
