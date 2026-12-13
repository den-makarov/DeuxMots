# Application design and milestone status

## Goal

Provide a simple way to practice common English and French words through random flashcards. Favor a focused experience over features that require accounts or tracking.

## Initial experience

1. Open the application and see a randomly selected word in the chosen direction.
2. Reveal the translation by tapping the card or a clearly labeled button.
3. Choose **Next** to draw another card, initially showing only the prompt.
4. Switch between English → French and French → English.

Keep controls usable with touch and keyboard, provide visible focus states, and ensure readable contrast and screen-reader labels. Adapt the layout to mobile and desktop. Avoid word groups, scores, and progress dashboards.

## Random selection and state

Load the bundled vocabulary into the browser. Shuffle or sample without replacement within the current session so cards do not repeat until the available set has been exhausted; then reshuffle. Session memory is temporary and resets on reload or closure. Changing direction resets the current deck. No user accounts, server-side state, or persistent learning history are required.

## Vocabulary

The initial target is 3,000 English–French pairs. This is a working scope assumption, not 3,000 independently ranked words in each language. A frequency ranking depends on its corpus; translation is not always one-to-one. Source, licensing, attribution, coverage, and the definition of “common” must be established before publishing.

Each entry currently has a stable ID, English and French text, and IPA transcription for each language. English prompts link to an Oxford Learner’s Dictionaries search; French prompts link to a selected Larousse entry when a reviewed entry path is available. Part of speech, French gender, alternate translations, and source metadata may be added when useful. Validate required fields, duplicates, and malformed entries; review ambiguous translations and record source licenses. Do not present the dataset as verified until it has been reviewed. In the reverse direction, any alternate translations should be displayed clearly rather than assumed interchangeable.

## Architecture

- Static HTML, CSS, and client-side JavaScript with no build step.
- Bundle vocabulary as a local data file; choose cards entirely in the browser.
- No backend, database, authentication, or external API required.
- Keep the application independent of a hosting provider. The packaged Python server supports trusted local networks over HTTP; use an HTTPS server or reverse proxy for public hosting.
- Optional later enhancement: a web app manifest and service worker for Home Screen installation and offline use after the first successful visit. Offline caching adds device storage and must not be confused with persistent learning progress. Test updates and recovery if cached files are removed.

## Delivery and verification

The initial implementation uses ten unreviewed sample entries, as agreed for this milestone. The larger, licensed dataset and public deployment remain future work.


1. Select and document a vocabulary source and redistribution terms; prepare and validate the dataset.
2. Implement the card, reveal, next, and direction controls with a small responsive layout.
3. Check both directions, session shuffle and reset, empty or invalid data handling, keyboard operation, and mobile layout.
4. Deploy the static files to the chosen host over HTTPS; verify a fresh visit and subsequent updates. If offline support is included, test a first online load followed by an offline revisit.

## Hosting decision

A portable tarball and optional systemd installer are available for a local Linux server. The application has been installed as a systemd service on old-lenovo; service restart and successful requests from a local-network browser have been verified by the operator. A public host and domain have not been selected.

## Open questions

- Which licensed source will supply the word pairs and translations, and what review standard is appropriate?
- Offline installation is deferred; reconsider it after the basic app.
- Which public host and optional custom domain should be used, if public deployment is desired?
- English → French is the initial default; revisit if learner feedback suggests a first-use choice.
