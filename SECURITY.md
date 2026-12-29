# DeuxMots security assessments

Use this procedure for changes and standalone reviews. For a standalone
assessment, identify the revision, deployment profile and components in
scope. Review the whole selected data flow, including unchanged consumers.
Use local, disposable fixtures. Keep live services and private data out of tests.

## Classify before editing

Follow the highest applicable row. Revisit the decision on the final diff.
These are review procedures. [CI](.github/workflows/ci.yml) automates only
part of the evidence.

| Risk | Examples | Evidence before merge or deployment |
| --- | --- | --- |
| Low | Copy, styling or documentation with unchanged behavior and authority | Self-review, relevant checks and why exposure is unchanged |
| Standard | Deck behavior, rendering, parsing within existing limits, dependency patches | Also record affected boundaries, regression and rejection tests, dependency review where relevant |
| High | Authorization, session or TLS changes, private data publication, destructive writes, migrations, CI privileges, changes to gates or agent authority | Also obtain independent review of the final diff, assessment and recovery plan |

For high risk, record the reviewer and reviewed revision. If review is
unavailable, finish local checks and flag approval as pending. Reassess
changes after review. Do not approve your own exception.

## Assess each affected boundary

1. Trace the input from its source through validation to every reader,
   write, log, cache and exported artifact. Name the actor, asset and
   permitted operation. Note excluded surfaces and why they are unaffected.
2. Describe a plausible failure and its impact. Locate the actual control
   in code or configuration. Mark missing controls explicitly.
3. Try an allowed case and a rejection case. Check what was returned,
   what persisted and whether recovery works. Record the test name or
   sanitized observation. Distinguish inspection from execution.
4. Recheck the final revision after fixes. Record residual exposure,
   unresolved findings, owner and follow-up date in the
   [review record](.github/pull_request_template.md) or private equivalent.

| Data flow | Control to inspect | Example evidence to collect |
| --- | --- | --- |
| CSV or reference data → release | Validate fields and IDs, bound ingestion, preserve review status and provenance | A duplicate ID stops publication and leaves the prior release usable |
| Local files → public package | Select sample inputs and explicit files | Inspect archive paths and generated content for a synthetic private marker, including credits |
| Vocabulary → browser | Render text literally and restrict link destinations | Markup stays visible as text and an unsupported URL creates no active link |
| Learner → catalog | Enforce group access server-side across releases and derived views | A guest cannot read restricted cards or credits from a retained release. An authorized user can read the intended group |
| Sign-in → account operations | Verify provider identity, invitation, session and request origin as applicable | Fake provider rejection creates no session. A signed-out session cannot mutate state |
| Installer → persistent state | Separate binaries, read-only releases, account database and backups | Interrupted upgrade preserves the previous install. Restore a temporary backup and compare records |
| HTTPS → backend | Constrain host, forwarded identity, upstream and secret access | An unexpected host never reaches the local test upstream |
| CI or agent → repository | Minimize granted permissions and isolate untrusted text | Check event, token scope and artifact contents. A failed check prevents a successful job |

## Dependencies and findings

Review manifest and lockfile diffs, transitive additions, upstream ownership,
licenses, install hooks and new file or network access. Pin Actions to full
commit hashes and check the release tag and upstream diff on each weekly
Dependabot proposal. CI runs `npm audit --include=dev --audit-level=high`
before installation. High and critical advisories or an unavailable audit
fail the job. Review lower severities and assign follow-up. For Go run the pinned
`govulncheck` command from CI inside each affected module. Review changed
Actions and external tools separately. Record tool version, date, affected
versions, reachability and available fixes. A failed or offline scan is
incomplete. A clean scan cannot establish application authorization.

Keep suspected vulnerabilities in a private maintainer channel. Include the
affected revision, impact, sanitized evidence, proposed fix and retest result.
Never include credentials, private cards, personal records or host details in
public reports. If secrets may have escaped, pause distribution and notify
the owner privately for revocation and replacement. Verify affected artifacts
before resuming. Hold release for unresolved serious exposure, data loss
or access bypass pending remediation and independent reassessment.

Further guidance includes [OWASP threat modeling](https://community.owasp.org/Threat_Modeling),
[authorization checks](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
and [Go vulnerability management](https://go.dev/doc/security/vuln/).
