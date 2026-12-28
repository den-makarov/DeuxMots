# DeuxMots roadmap

Updated 2026-12-28 · Latest release [v0.1](https://github.com/den-makarov/DeuxMots/releases/tag/v0.1) · Development [0.2-dev](VERSION)

**Next decision — approve Elementary for practice.** All three new English Words levels have completed both review passes. Elementary has independent source support for every draft. The other two levels still have suggestions to confirm. All three remain in private preview pending editorial approval.

This page tracks development priorities and release criteria. The v0.2 and v0.3 scopes below are proposals. Application releases and dictionary publication are separate decisions.

## Completed milestones

| Date | Result |
| --- | --- |
| 2026-12-14 | Completed the original collection’s learning fields and pronunciation review across 100 English units and 13 French topics. [Browser checks](docs/deployment-readiness.md) covered keyboard controls and narrow layouts. |
| 2026-12-16 | Imported and checked [4,209,985 English and French reference entries](docs/wiktapi-proof.md). |
| 2026-12-19 | Released v0.1 with static flashcard practice. Added public sample CI on main. |
| 2026-12-23 | Started 0.2-dev, added feature and release workflows, and grouped long lists into pages of ten. |
| 2026-12-24 | Merged resumable draft review, independent source checks and confirmation markers in the review preview. |

## English Words review

The existing Pre-intermediate course has 2,729 playable cards. French has 330 distinct playable cards from 350 rows. The following drafts are additional to those decks.

| Level | Drafts assessed | First pass verified | Correction proposed | Unresolved on first pass | Second pass agreed | Needs confirmation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Elementary | 1,558 | 28 | 921 | 609 | 1,558 | 0 |
| Upper-intermediate | 3,661 | 0 | 1,330 | 2,331 | 2,805 | 856 |
| Advanced | 3,170 | 0 | 822 | 2,348 | 1,697 | 1,473 |
| **Total** | **8,389** | **28** | **3,073** | **5,288** | **6,060** | **2,329** |

All 545 batches were assessed. Neither pass has pending or claimed work. The two passes describe the same drafts, so their totals overlap. The second pass found independent support for 72.2% of drafts. Every remaining question has an AI suggestion usable in preview. Source agreement alone does not approve publication.

Run `python3 scripts/verify_drafts.py status` in the private checkout for live counts. Use the [review handoff](.agents/skills/deuxmots-review-status/SKILL.md) for follow-up. Keep individual questions, decisions and source material local.

## Proposed v0.2 — vocabulary expansion

Work through these steps in order. The public sample build stays available throughout.

- [ ] **P1 · Approve Elementary.** Review proposed changes, record editorial decisions and promote approved cards. Reconcile draft, duplicate, incomplete and playable counts before publication.
- [ ] **P1 · Review Upper-intermediate and Advanced for publication.** Decide whether flagged suggestions may enter practice. Preserve visible confirmation markers if allowed. Otherwise hold those items in preview and account for exclusions.
- [ ] **P1 · Validate all four levels.** Preserve Pre-intermediate as the default, existing references, group order and French topics. Test level switching, pagination, reveal, shuffle and reset on a phone and with a keyboard on the target deployment.
- [ ] **P2 · Release the application.** Confirm the approved collection works with the selected build, run `make lint check` and verify CI, the release tag and the published version using the [release workflow](.agents/skills/deuxmots-release/SKILL.md).

## Proposed v0.3 — dictionary migration

**P2 · Current focus is step 3 of 6.** Local parity checks passed and later steps have working implementations. Static CSV remains the default. The [migration plan](docs/wiktapi-migration-plan.md#milestones-and-acceptance-criteria) defines the full exit criteria.

| Step | Evidence so far | Remaining acceptance work |
| --- | --- | --- |
| 1. Self-hosting | Local reference import and lookups verified | Measure capacity, import time and latency on intended hardware and verify the pinned runtime. |
| 2. Content preservation | Local English and French checksums and payloads matched | Repeat parity and isolation checks for the final selected snapshot. |
| 3. Enrichment | Initial collection coverage measured and review tooling available | Review senses, examples, IPA, audio rights and provenance. Record accepted changes or deliberate retention for every row. |
| 4. Static publication | Immutable release tooling available | Rebuild the approved snapshot with notices and reviewed assets. Verify standalone operation without reference services. |
| 5. API loading | Opt-in API, static provider and details/audio controls implemented | Verify equivalent decks, stable release handling and recovery from unavailable data or audio. |
| 6. Deployment | Packaging and installation tools available | Verify Linux installation, phone and LAN access, service outage behavior, backup restore and rollback before switching defaults. |

Use the [dictionary workflow](docs/dictionary-workflow.md) to reproduce the checks. Complete step 1 before claiming self-hosted enrichment and steps 2–5 before production cutover.

## Later work

- **P3 · Editorial follow-up.** Resolve outstanding suggestions by level, prioritizing reported mistakes. Recheck the counts after each review cycle.
- **P3 · Additional courses.** Plan Collocations, Idioms and Phrasal verbs separately under the [course structure](docs/application-design.md#english-levels-and-vocabulary-types). Publish each only after content review and navigation checks.

## Keeping this roadmap current

Every feature PR should check this page, update affected milestones and open tasks, and link supporting evidence. Record a feature as shipped only after release. After publication, update the release link, development version and remaining work in the development bump PR. Refresh the date and review totals when the snapshot changes.

Use [issues](https://github.com/den-makarov/DeuxMots/issues), [pull requests](https://github.com/den-makarov/DeuxMots/pulls) and [CI runs](https://github.com/den-makarov/DeuxMots/actions) for live engineering status.
