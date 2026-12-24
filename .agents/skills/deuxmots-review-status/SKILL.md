---
name: deuxmots-review-status
description: "Audit private DeuxMots draft review progress, remaining work and correction or unresolved queues. Use for status and handoff, not to claim or approve records."
---

# Review handoff

Use the shared DeuxMots checkout containing data/private. Do not claim work, change decisions, export private content or publish. Run `python3 scripts/verify_drafts.py status`. Missing checkpoints require locating the original checkout before starting a fresh queue. If inputs differ, preserve the database and report the mismatch. Never replace it automatically.

Report totals and per-level counts. Missing count keys mean zero. Reviewed = verified + correction + unresolved. Remaining = pending + claimed. Expired claims are pending. reviewedBatches includes batches with all rows assessed even when issues remain. Never describe assessed rows as all verified unless every outcome is verified. Verification is separate from publication approval.

Report the second pass separately from `sourceCheck`, per level. Agreed means independent sources support the record, `AI-suggested, needs confirmation` means the user accepts the AI value for now while its question stays open at low priority, ask means a question without a usable value, and pending means a first review without a source check. If `sourceCheck` is absent, that pass has not started. List questions with `python3 scripts/verify_drafts.py questions --level LEVEL`, paging with `--after N`. Do not reopen records or record answers here.

For follow-up use `python3 scripts/verify_drafts.py issues` then `issues --after N` with the last position for each page of 20. Restart pagination after workers finish to catch late saves. Inspect a specific result with `python3 scripts/verify_drafts.py show en:LEVEL:ID`. Compare stored draft values with the ordered review, including proposals in unresolved rows. Summarize by category and give record IDs and next actions privately when requested. Keep the original decisions intact. Any application of patches requires a separate editorial decision.

For remaining work give a ready-to-use $deuxmots-verify prompt for unreviewed records or $deuxmots-source-check prompt for reviewed ones, naming the level and stable worker. Reuse the prior worker name only when its session has stopped. Active workers need distinct names and the same local checkpoint database. Never distribute personal dictionaries to remote agents.
