---
name: deuxmots-feature
description: "Implement and ship a DeuxMots feature when asked to start the feature workflow, including “Let's implement new feature”. Use for end-to-end delivery through old-lenovo and GitHub, not for design discussion, review or local-only edits."
---

# Deliver a feature

1. Identify the requested behavior and acceptance criteria from the conversation. If the feature is unspecified, ask what to build. Read AGENT.md, README.md, ROADMAP.md and docs/application-design.md. Respect any narrower scope the user gives.
2. Fetch origin. Check the working tree, existing branches and PRs. Resume matching work when present. Otherwise branch from current origin/main with a descriptive codex/ name. Carry over only related pending changes. Preserve unrelated work, using a separate worktree if necessary.
3. Implement and add regression coverage. Check ROADMAP.md against the feature. Update affected milestones, remaining tasks, acceptance criteria and snapshot date in the same PR. Distinguish implementation from publication. Inspect the diff, stage only intended source files and commit. Keep private data, builds and credentials out of Git and PRs.
4. Check the old-lenovo SSH alias and the installed service, port and catalog before choosing the build. Compare the running release ID with local data/local/private-{enriched,migration}/releases/current or historic release manifests. Preserve the existing profile and port. Resolve ambiguity before installing.
5. Install locked dependencies with npm ci if needed. Run the matching build below. Both builds run make check first, including unit tests, lint and the sample package smoke test. Verify the resulting release.json appVersion matches VERSION and the current short commit. Compare catalog counts with the installed version and investigate unexpected content changes.
   - Enriched drafts on port 8000 use `make build-enriched` then `make deploy-enriched TARGET=old-lenovo PORT=8000`. Substitute the actual port.
   - Regular private uses `make build-private` then `make deploy TARGET=old-lenovo`.
6. Verify the deployed catalog release ID, About version and actual feature behavior in a browser on the target, including narrow layouts and keyboard access for UI changes. Use SSH forwarding if needed. For defects, fix and commit, then repeat from the checks and rebuild. If the host is unavailable, complete independent local checks and stop before pushing.
7. Push the verified branch with git push -u origin HEAD. Create or update a GitHub PR against main with the behavior and verification results. Wait for the push workflow on the exact HEAD with `gh run list --workflow ci.yml --event push --commit "$(git rev-parse HEAD)"` and `gh run watch RUN_ID --exit-status`. Allow for registration delay. Missing, skipped or cancelled checks do not count as success.
8. Inspect failures with gh run view RUN_ID --log-failed. Fix, commit, rerun local checks, redeploy and verify before pushing again. Recheck CI for every new SHA. Stop on repeated identical failures with no new remedy, unavailable infrastructure or missing authorization. Report the last verified step and blocker.
9. Confirm the PR head still matches the tested commit and all checks and required reviews pass. Merge with `gh pr merge NUMBER --merge --match-head-commit "$(git rev-parse HEAD)"`. Never bypass protections. Fast-forward local main when safe, verify the merge and monitor main CI. Report the PR, deployed version, merge and check results.
