# Application design and milestone status

## Status

The application implements English unit-group selection and beginner French topic selection using a generated browser module built from the draft CSVs. It includes reveal and next controls, session-only shuffling, coverage messages and English dictionary searches. It has no accounts, backend or persistent progress. Public samples include IPA for both languages. Alternative dictionaries may supply IPA and explicit French dictionary URLs.

Public builds contain ten English sample words across three groups and ten French sample words across three small topic groups. Full personal collections live in the ignored `data/private/` directory and are chosen explicitly when building. The public dummy/sample CSVs are always the default for `make build`. Select a full dictionary folder explicitly with `make build DICTIONARY_DIR=data/private` (or an absolute folder path); the same argument works with `start`, `check`, and `package`. Individual language CSV paths are also configurable. Incomplete-entry filtering and duplicate handling apply to whichever collection is selected. See [dictionary inputs](../data/README.md) and [the dictionary design](dictionary-design.md).

The earlier systemd package was verified on a local network. The 2026-12-14 review passed sample and selected private-input tests, lint, extracted-package HTTP checks, and browser interaction/mobile-layout checks. The software is ready for a bounded internal trial with eligible draft content; deployment of this revision to a Linux systemd service and acceptance on a separate LAN device remain deployment steps. See the [readiness record](deployment-readiness.md). See [the local-network trial guide](user-testing.md) for the acceptance checks and feedback process.

## Learning experience

The learner is intermediate in English and a beginner in French. The two modes intentionally use different structures:

- **English:** choose a vocabulary group, see an English prompt, then reveal an English meaning, an English example, and a close French analogue. Link to an Oxford dictionary search.
- **French:** choose a broad beginner topic group, then practice its words. See a French prompt, then reveal its English equivalent and reviewed supporting content when available. Link to the supplied Larousse entry URL, or a Larousse word lookup when no URL is supplied.

Use pronunciation transcriptions when reviewed data is available. Both public sample CSVs contain IPA. Alternative collections may omit it; missing IPA must not prevent a card from working or be invented. French group titles come from the CSV `group` column; `chapter` remains internal metadata. Full French topics target 20–30 eligible cards. Small public samples and older CSVs are exceptions.

Default to English and its first available group. Shuffle the selected group in either language without replacement; reshuffle when exhausted. Switching language or group resets the deck and hides the answer. Session state resets on reload. Handle unavailable, empty, incomplete, or invalid data clearly; only eligible entries enter a practice deck.

Keep controls touch-friendly, responsive, and keyboard accessible, with visible focus, appropriate language labels, readable contrast, and screen-reader announcements. No scores, accounts, or progress dashboard are planned.

## Data and delivery

The English CSV contains grouped terms, meanings, examples and French analogues. The French CSV supplies broad beginner topics in its `group` column. Public samples are intentionally small; alternative and private collections may contain unfinished entries. Review vocabulary, translations, and supporting descriptions before treating the content as complete. Validate IDs, group membership in both languages, required fields and dictionary links; retain incomplete records for review rather than silently treating them as complete. Duplicate French candidates need review before joining their topic deck.

The application remains static and portable. A Python build step validates the explicitly selected CSVs (public samples by default) and writes a generated JavaScript data module; there is no need for a backend, external API, or persistent state. The packaged Python server serves application assets only and sends no-store headers for updates. It is for trusted local networks over HTTP; public hosting should use HTTPS. Offline installation is deferred.

Before release, verify both modes, English and French group selection, deck exhaustion and reset, empty and invalid data, dictionary links, keyboard interaction, narrow screens, and packaged deployment. Report the number of eligible and incomplete entries without claiming the draft collection is complete.

## Open questions

- Further vocabulary breadth and staged beginner progression are future content enhancements; existing-row review is tracked with the selected dictionary.
- Public hosting and a domain are deferred; they are not prerequisites for the trusted-LAN internal trial.

## Planned next architecture: self-hosted dictionary enrichment

The [WiktApi migration plan](wiktapi-migration-plan.md) describes the proposed next milestone. Keep the current learning flows and add reviewed pronunciation playback and optional details. A self-hosted WiktApi reference database supplies enrichment candidates; a separate DeuxMots curated database owns stable groups, cards, accepted content and provenance. Lexical updates must not automatically replace reviewed learning material.

Migration starts with a compatible static export and adds a read-only application API after content parity and enrichment are validated. The current static implementation and commands remain in effect until those milestones are implemented. Accounts and persistent learner progress remain outside scope; public samples remain the default.
