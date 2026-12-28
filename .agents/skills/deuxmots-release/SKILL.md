---
name: deuxmots-release
description: "Create and publish a DeuxMots GitHub release and start the next development version when asked to ship a release or “Create new release”. Exclude feature work, dictionary publication and release planning."
---

# Publish a DeuxMots release

1. Fetch origin and tags. Inspect git status, origin/main:VERSION, recent releases, open version PRs and current main CI. Preserve other work. Use a clean checkout of origin/main. Check for an interrupted run before changing anything. Respect explicit version or scope instructions.
2. Derive the release by stripping exactly one trailing -dev from VERSION. For example, 0.2-dev becomes 0.2 with tag v0.2. Increment the last numeric component for the following development version (0.3-dev, or 1.2.4-dev after 1.2.3). Verify the release advances the latest published version. Never move existing tags or duplicate releases.
3. On a release branch from main change only VERSION to the stable number. Complete the version PR procedure below. Fetch main, verify the merge commit contains the expected VERSION, and check out that exact commit in a clean worktree. Run npm ci and make check with public samples. Check the built About page for the stable version and seven-character commit.
4. Review changes since the prior tag for release notes. Publish from the verified merge SHA with `gh release create "v$version" --target "$sha" --title "DeuxMots $version" --generate-notes`. Follow prior release conventions for public artifacts. Never attach private data or deployment bundles. Verify the public release, tag target and tag CI before proceeding.
5. Only after publication, branch from updated main and set VERSION to the next development version. Update ROADMAP.md in this same PR with the verified release link and date, shipped scope, new development version and outstanding work. Keep proposals separate from commitments and dictionary approval separate from application publication. Complete the version PR procedure again. Verify origin/main and report the release URL, tag, SHA, checks and new development version.

## Version PR procedure

Commit only VERSION for the stable PR. Include ROADMAP.md with VERSION for the development bump. Install locked dependencies if needed and run `make lint check` with public samples. On success push the branch and create a GitHub PR targeting main. Use `gh run list --workflow ci.yml --event push --commit SHA` to locate the exact push run, allowing for registration delay. Wait with `gh run watch RUN_ID --exit-status`. Check all PR checks and required reviews. If main has advanced, reconcile and retest before merging. Use `gh pr merge NUMBER --merge --match-head-commit SHA` and verify the resulting main commit passes CI too.

## Recovery

Resume a matching branch, PR, stable merge or tag after verifying its SHA and contents. If a matching tag already exists without a release, use --verify-tag after checking its target. If already published, complete only outstanding checks and the development bump. A stable VERSION without a corresponding release PR needs investigation. Stop on conflicting versions, failed or missing checks, blocked merges or ambiguous publication state. Report the precise resume point. Do not force-push, bypass protections, deploy or publish a dictionary during this workflow.
