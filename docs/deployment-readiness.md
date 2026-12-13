# Internal-trial deployment readiness — 2026-12-14

The application is ready to deploy to a trusted local-network server for a bounded internal trial using currently eligible draft vocabulary. This is a software readiness decision, not a declaration that alternative dictionaries are complete or independently language-certified. Installing this revision on the target server and checking a separate LAN device remain operator actions.

## Reviewed design and implementation

- English unit groups and French beginner topic groups filter independent practice decks. Language/group changes and Next conceal the answer; the selected deck shuffles without replacement.
- English reveals a meaning, French analogue and example. French reveals its English equivalent and supplied supporting explanations/example. IPA appears when supplied. Oxford searches use the English prompt; French uses its supplied Larousse entry or a word lookup.
- Language attributes, labelled controls, keyboard reveal, visible focus, empty/error states, word references, and responsive layouts support the internal trial. No accounts, backend, analytics or persistent progress are required by the current design.
- The CSV builder validates selected inputs, stable language-scoped IDs, groups and links; incomplete entries are excluded and duplicates counted. Content eligibility is separate from editorial/source review.
- Public samples remain the default. Private CSVs, checkpoints, generated browser data and deployment output stay ignored. A private-data deployment necessarily exposes its compiled vocabulary to its intended users; the source CSVs and private notes are not packaged or served.
- The packaged server allows only application assets, disables directory listing and caching, and provides no authentication or HTTPS. Its intended scope remains a trusted LAN. The foreground runner and systemd installer are documented, including update/rollback and log inspection.

## Verification performed

- Sample inputs: 9 JavaScript and 7 Python tests, ESLint, tarball validation, and extracted-package GET/HEAD checks passed.
- Selected private inputs: the same automated gate and package checks passed. Both languages have eligible cards with valid group references; metadata counts match generated cards.
- Package checks confirmed executable runner/installer scripts, shell syntax, no Apple archive metadata, no source-data/Git/script directory exposure, and no stale-cache responses.
- Live browser review confirmed English and French group switching, IPA, concealed answers, keyboard reveal with Enter/Space, Next reset, Oxford/Larousse links and stable references. A long English expression and French explanations fit 320px and 375px widths without horizontal scrolling. No browser console warnings/errors were observed. Temporary review servers were stopped.
- A private French dictionary link with a mismatched sense was corrected and validated. Full completion counts, closure decisions, evidence and remaining per-word tasks are kept with the private inputs, not in this public document.

The review did not perform a full screen-reader audit, certify all vocabulary accuracy, test every physical phone/browser, or reinstall the Linux service. Previous local-network installation success does not substitute for accepting this release on the target server.

## Follow-up review fixes (2026-12-14)

- The deck no longer shows the same card twice in a row when a group is exhausted and reshuffled; a regression test covers the cycle boundary.
- `THIRD_PARTY_NOTICES.md` is now served as plain text, linked from the page footer ("Credits & licences"), copied to `/opt/deuxmots` by `install.sh`, and verified by the package check. Previously the notice reached the archive but not installed deployments or the testers who see the CC BY-SA–derived pronunciations.
- After these fixes, sample and selected private inputs again passed 10 JavaScript and 7 Python tests, ESLint, and the extracted-package checks. The private-data package was then run from a fresh extracted directory on a LAN-reachable development machine for the internal trial; app assets returned 200 and non-application paths 404 over the LAN address.

## Build the intended release

For a demonstration using public samples:

```sh
make check
```

For an internal trial using the local full dictionaries:

```sh
make check DICTIONARY_DIR=data/private
```

Each command creates and verifies `dist/deuxmots.tar.gz`. A later package/check command replaces that archive with its newly selected data, so confirm which command produced the file you transfer. A standalone `make build` restores the checkout's generated module to samples but does not change an already packaged archive.

## Target-server acceptance still required

1. Keep the previous tarball for rollback and copy the selected new archive to the server.
2. Stop an existing `deuxmots` service, extract into a fresh directory, run `sudo ./install.sh`, then start the service. The installer registers but does not start or enable it.
3. Inspect `sudo systemctl status deuxmots` and `sudo journalctl -u deuxmots -n 30 --no-pager`.
4. Open `http://<server-address>:8000` from another LAN device. Check both language/group lists, reveal/next, IPA where supplied, external dictionary destinations and a phone layout. Reload any already open page.
5. Tell testers that vocabulary is draft and progress resets on reload. Collect corrections using the displayed language-scoped word reference and selected group.

Follow [package deployment and rollback](package-readme.md) and [the user-trial checklist](user-testing.md). Existing-row filling and curation have been reconciled with the private completion records. Optional vocabulary expansion remains outside that completed scope. Source-backed editorial pronunciations are distinguished from independently attested whole expressions, and source notices are included in the archive. Target-server installation and separate-device acceptance remain required.
