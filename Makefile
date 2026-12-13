.PHONY: build clean tests lint start stop package

PORT ?= 8000
HOST ?= 127.0.0.1
PYTHON ?= python3

# The application is static and needs no build step.
build:
	@echo "Nothing to build."

tests:
	npm test

lint:
	npm run lint

start:
	$(PYTHON) scripts/dev-server.py start --host "$(HOST)" --port "$(PORT)"

stop:
	$(PYTHON) scripts/dev-server.py stop

package: build
	@rm -rf dist/deuxmots
	@mkdir -p dist/deuxmots
	@cp index.html style.css favicon.ico README.md dist/deuxmots/
	@mkdir -p dist/deuxmots/src
	@cp src/*.js dist/deuxmots/src/
	@cp scripts/run.sh scripts/install.sh dist/deuxmots/
	@chmod +x dist/deuxmots/run.sh dist/deuxmots/install.sh
	@COPYFILE_DISABLE=1 tar --no-xattrs --no-acls -czf dist/deuxmots.tar.gz -C dist deuxmots
	@echo "Created dist/deuxmots.tar.gz"

clean: stop
	@rm -rf dist
