# DeuxMots roadmap

Updated 2026-12-29 · Latest release [v0.3](https://github.com/den-makarov/DeuxMots/releases/tag/v0.3) · Development [0.4-dev](VERSION)

**v0.3 is closed.** The private LAN deployment runs on the new Go server. The public release contains only sample vocabulary. Accounts for v0.4 are next, starting with users, invitations and Google sign-in.

This page tracks development priorities and release criteria. Application releases and dictionary publication are separate decisions.

## Completed milestones

| Date | Result |
| --- | --- |
| 2026-12-14 | Completed the original collection’s learning fields and pronunciation review across 100 English units and 13 French topics. [Browser checks](docs/deployment-readiness.md) covered keyboard controls and narrow layouts. |
| 2026-12-16 | Imported and checked [4,209,985 English and French reference entries](docs/wiktapi-proof.md). |
| 2026-12-19 | Released v0.1 with static flashcard practice. Added public sample CI on main. |
| 2026-12-23 | Started 0.2-dev, added feature and release workflows, and grouped long lists into pages of ten. |
| 2026-12-24 | Merged resumable draft review, independent source checks and confirmation markers in the review preview. |
| 2026-12-28 | Released v0.2 with group pagination, resumable review and source-checked LAN builds. Verified the separate private package against all 8,389 new entries. |
| 2026-12-28 | Released v0.3 with a Go server for the private LAN deployment, protected card IDs, a working reload for expired pages and tested recovery. |

## English Words review

The existing Pre-intermediate course has 2,729 playable cards. French has 330 distinct playable cards from 350 rows. The following drafts are additional to those decks.

| Level | Drafts assessed | First pass verified | Correction proposed | Unresolved on first pass | Second pass agreed | Needs confirmation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Elementary | 1,558 | 28 | 921 | 609 | 1,558 | 0 |
| Upper-intermediate | 3,661 | 0 | 1,330 | 2,331 | 2,805 | 856 |
| Advanced | 3,170 | 0 | 822 | 2,348 | 1,697 | 1,473 |
| **Total** | **8,389** | **28** | **3,073** | **5,288** | **6,060** | **2,329** |

All 545 batches were assessed. Neither pass has pending or claimed work. The two passes describe the same drafts, so their totals overlap. The second pass found independent support for 72.2% of drafts. Each remaining question has a marked AI suggestion in the private LAN release. Source agreement alone does not approve publication.

Run `python3 scripts/verify_drafts.py status` in the private checkout for live counts. Use the [review handoff](.agents/skills/deuxmots-review-status/SKILL.md) for follow-up. Keep individual questions, decisions and source material local.

## v0.2 — vocabulary expansion (closed)

- [x] Publish the application after sample tests, CI and release tag verification.
- [x] Build the private LAN package with all four English levels and existing French topics. Verify all new IDs and confirmation markers against the source checks.
- [x] Deploy and accept the private LAN release. The live release ID and group catalog matched the verified package of 11,448 cards across 374 groups. The project owner spot-checked random cards across levels, groups and both languages and found no issues in the sample.

Release acceptance used sampling. The 2,329 suggestions still awaiting confirmation retain their markers and remain in the editorial backlog.

## v0.3 — migration close-out (closed)

Reduced on 2026-12-28 to the work that accounts depend on, including the new server. Every one of the 11,448 cards already has a meaning, translation and example, so another review of every row is not planned.

- [x] Check that card IDs are stable. No card or group ID changed across nine enriched and five base releases.
- [x] Add an [automatic release check](docs/dictionary-workflow.md#immutable-releases-api-and-rollback) that stops when a card ID disappears or its prompt changes unexpectedly.
- [x] Test [backup, restore and rollback](docs/dictionary-workflow.md#backup-and-recovery) on old-lenovo. A broken update restored v0.2 by itself after 9.7 seconds. Recovery from the backup took under a second. Files, service and catalog were identical afterwards.
- [x] Confirm locally that practice recovers when the API is unavailable and after a release changes. An expired page now offers a working reload button.
- [x] Run the private LAN deployment on a [Go server](README.md#go-server) with the same read-only API. This is stage 1 of the [accounts design](docs/accounts-technical-design.md#delivery-order).

**Pronunciation recordings were dropped on 2026-12-28.** A local pilot found suitable recordings for 3,171 of 11,448 cards (27.7%), 26.4% of English and 72.4% of French, and for few phrases. Learners can use the Oxford and Larousse links or the browser's read-aloud feature. The existing optional audio support stays in place unused.

The [migration plan](docs/wiktapi-migration-plan.md#milestones-and-acceptance-criteria) keeps the original six steps for reference. Use the [dictionary workflow](docs/dictionary-workflow.md) to reproduce its checks. Static samples remain the public default.

## v0.4 — user accounts and personalization (planned)

Validate the [accounts and personalization requirements](docs/accounts-and-personalization.md) on the private LAN before opening internet access. The [technical design](docs/accounts-technical-design.md) proposes a Go server and lists the [decisions](docs/accounts-technical-design.md#decisions) made so far.

- [x] **Stage 1.** Go server with the existing read-only API, released in v0.3.
- [x] **Stage 2.** Invitations, users, admin commands and Google sign-in, tested on one computer with a made-up Google. Off by default and not deployed.
- [x] **Stage 3.** Guest limits, demonstration groups, locks with sign-in and a reduced credits page. Checked as a guest against every group and card of the private release. Off by default and not deployed.
- [ ] **Stage 4.** The [installer, daily backups and restore](docs/dictionary-workflow.md#accounts-on-the-server-in-development) and the [HTTPS proxy](docs/https-setup.md) are built and tested locally. The domain, real Google sign-in and a restore drill on old-lenovo remain.
- [ ] **4.1–4.3** Add persistent accounts, manual invitations, email/password and Google sign-in with verified linking.
- [ ] **4.4** Show guests the full course catalog and enforce one demonstration group per language, level and vocabulary type.
- [ ] **4.5** Add private personal groups and Favorites using stable card IDs.
- [ ] **4.6–4.8** Track visits and reveals, provide a personal dashboard and synchronize profile preferences.
- [ ] **4.9** Verify access boundaries, persistence, backup and restoration, and desktop and mobile practice on old-lenovo.

### Security follow-up before public access

The maintainer owns these checks for v0.4. Review outstanding items before
the next release and record evidence privately for any sensitive checks.

- [ ] **M-01 · Deployment.** Complete Stage 4 on the target LAN host. Verify
  the real domain and certificate, Google sign-in for an invited account,
  refusal for an uninvited account and guest restrictions after sign-out.
- [ ] **M-02 · Recovery.** Run the [restore checklist](docs/dictionary-workflow.md#restore-accounts-and-reconcile-access)
  on the target using disposable accounts. Confirm a disabled user, deleted
  user and revoked invitation remain denied after reconciliation. Check that
  an approved user can sign in again. Reconciliation is manual.
- [x] **L-01 and L-02 · CI.** [Independent review](https://github.com/den-makarov/DeuxMots/pull/17)
  covered pinned Actions, weekly updates and the npm audit gate.
  [CI](https://github.com/den-makarov/DeuxMots/actions/runs/52457023548) and
  [Dependabot's GitHub Actions update check](https://github.com/den-makarov/DeuxMots/actions/runs/52457033602)
  passed on `main` at `cb11c82`.
- [x] **I-01 · GitHub protections.** On 2026-12-29, enabled Dependabot alerts
  and security updates, confirmed secret scanning and push protection, and
  enabled CodeQL default setup with weekly scans. The
  [first scan](https://github.com/den-makarov/DeuxMots/actions/runs/52470188477)
  completed on `main` at `cb11c82` for Actions, Go, JavaScript/TypeScript and Python.
- [ ] **I-01 · Alert review.** Before the next release, the maintainer should
  review the [code scanning alerts](https://github.com/den-makarov/DeuxMots/security/code-scanning)
  privately, record each disposition and verify any fixes with a fresh scan.
- [ ] Complete independent [security review](SECURITY.md) of the deployment,
  recovery evidence and remaining findings before opening internet access.

## v0.5 — public internet deployment on AWS (planned)

Follow v0.4 acceptance with an HTTPS deployment, domain setup, monitoring, backups, rollback and cost controls. Check vocabulary and media redistribution rights before exposure. Retain invitation-only accounts and guest limits. Keep private data and credentials out of public builds and Git.

## Later work

- **P3 · Dictionary enrichment.** Extend senses, examples and IPA from the local reference dictionary, and verify self-hosting on the target hardware. Moved from v0.3.
- **P3 · British IPA.** Review British IPA found for 148 of the 3,325 English cards without IPA. Optional work moved from v0.3.
- **P3 · Editorial follow-up.** Resolve outstanding suggestions by level, prioritizing reported mistakes. Recheck the counts after each review cycle.
- **Proposed v0.6 · Additional courses.** Plan Collocations, Idioms and Phrasal verbs separately under the [course structure](docs/application-design.md#english-levels-and-vocabulary-types). Publish each only after content review and navigation checks.

## Keeping this roadmap current

Every feature PR should check this page, update affected milestones and open tasks, and link supporting evidence. Record a feature as shipped only after release. After publication, update the release link, development version and remaining work in the development bump PR. Refresh the date and review totals when the snapshot changes.

Use [issues](https://github.com/den-makarov/DeuxMots/issues), [pull requests](https://github.com/den-makarov/DeuxMots/pulls) and [CI runs](https://github.com/den-makarov/DeuxMots/actions) for live engineering status.
