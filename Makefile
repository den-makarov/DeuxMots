.PHONY: build clean tests lint start stop package check

PORT ?= 8000
HOST ?= 127.0.0.1
PYTHON ?= python3
DICTIONARY_DIR ?= data/samples
ENGLISH_CSV ?= $(DICTIONARY_DIR)/english-terms.csv
FRENCH_CSV ?= $(DICTIONARY_DIR)/french-candidates.csv

# Convert editable CSV dictionaries into a portable browser module.
build:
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
	@cp index.html style.css favicon.ico dist/deuxmots/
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
	@rm -f src/dictionaries.generated.js

check: tests lint package
	$(PYTHON) scripts/check_package.py dist/deuxmots.tar.gz
