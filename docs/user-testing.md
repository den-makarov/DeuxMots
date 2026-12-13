# Local-network user trial

## Readiness and scope

This is a draft vocabulary trial for a small group of invited users on a trusted local network. Test both usability and content accuracy. It is not a claim that the full dictionary has been completed or independently reviewed.

The public sample build contains ten English words in three groups and ten French words in three small topics. For a trial with a personal dictionary, explicitly select the ignored `data/private/` directory or other compatible CSV inputs. Availability, omitted entries, and optional pronunciation or dictionary links depend on those inputs. The build prints coverage for the selected collections.

## Release preparation

With the development dependencies installed using `npm ci`, run:

```sh
make check
```

This validates dictionary data, runs JavaScript and Python tests, lints JavaScript, builds the tarball, extracts it, and starts a temporary local server for an HTTP smoke check. The smoke check always stops its server. The check verifies asset loading, content types, no-store headers, and that scripts, internal metadata and directories are not served. It does not install a service or change the deployed application.

Default checks and packages use only public samples. Use `make check DICTIONARY_DIR=data/private` to check and package the full local collection instead; independent `ENGLISH_CSV` and `FRENCH_CSV` overrides also work. The resulting package includes the selected vocabulary for its intended audience. See [dictionary inputs](../data/README.md).

Use `dist/deuxmots.tar.gz` for deployment. Keep the previous package for rollback. Follow the [package deployment instructions](package-readme.md); the extracted tarball also includes those instructions as `README.md`.

## Deployment acceptance

After installing and starting the new service on the target Linux machine:

1. Check `sudo systemctl status deuxmots` and `sudo journalctl -u deuxmots -n 30 --no-pager`. Confirm that this revision is serving assets without errors.
2. Open `http://<server-address>:8000` from a separate device on the same network. Reload an already open page after deployment.
3. Confirm that English starts on the first available group, the group list loads, and a different group produces words from that group.
4. Reveal the meaning, French analogue, English example and Oxford link. Next should conceal the answer. Test these controls with Tab and Enter/Space as well as touch.
5. Switch to French. The selector must show French topic names and counts. Choose another topic and confirm only its cards appear, with concealed answers. Reveal English translations, available French examples, and the Larousse link. Return to English and confirm the first group and a concealed answer.
6. Repeat on a phone, with a narrow viewport and a long prompt. Confirm there is no horizontal scrolling and controls remain usable.

The automated package check covers the application server and archive. The target machine's service installation, firewall, name resolution, and actual phone browser require the deployment checks above. Do not describe this revision's Linux installation or all phone browsers as verified until those checks are done there.

## Feedback and follow-up

Give testers the URL and explain that content is provisional and progress resets on reload. Ask them to report the word reference shown under the card, language/group, expected result, actual result, and browser/device. Screenshots help with layout issues. Feedback can go through your existing communication channel; the app has no accounts, analytics, feedback backend, or learning-history storage. The web server still produces ordinary HTTP access logs.

Record content corrections against stable word IDs. Fix incorrect translations, misleading meanings, unusable examples, or broken controls before inviting more users. Completing and reviewing alternative dictionary content and adding optional pronunciation can be handled independently of the public samples.

## Local verification record

The 2026-12-13 review verified language and group switching, Health card content, keyboard reveal and next, and error recovery after a missing app module. The packaged interface fit 320- and 375-pixel browser viewports without horizontal overflow. Small text labels were adjusted and their foreground/background contrast checked against 4.5:1. These checks are browser-based, not a substitute for checking the actual phones used in the trial or a full screen-reader audit. The automated gate includes JavaScript tests, Python tests, lint and the package smoke check. Current tests also enforce the public sample limits and source-selection behavior. Target-server acceptance remains an operator step after deploying this revision.


The 2026-12-14 readiness review repeated the automated gates for sample and selected private inputs and checked the current packaged interface in a browser: both group selectors, keyboard reveal, Next reset, supplied IPA and dictionary links, and long-card layouts at 320px/375px with no horizontal overflow or console warnings/errors. See the [readiness record](deployment-readiness.md) for scope and target-server steps. Private task records distinguish integrated patches from closed filling tasks; remaining dictionary work is not treated as completed by a passing software gate.
