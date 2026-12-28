# v0.4 requirements — user accounts and personalization

Approved for planning on 2026-12-28. Implementation follows v0.3 and precedes the [v0.5 AWS deployment](../ROADMAP.md). Validate the account-enabled application privately on old-lenovo. Preserve the [existing practice experience](application-design.md) and the standalone, sample-only public build. The [technical design](accounts-technical-design.md) describes how to build it.

## Roles and access

| Capability | Guest | Active learner | Administrator |
| --- | --- | --- | --- |
| Browse all course group titles and practice demonstrations | Yes | Yes | Yes |
| Practice the full course collection | No | Yes | Yes |
| Manage own profile, groups and statistics | No | Yes | Yes |
| Manage invitations and account access | No | No | Yes |
| View aggregate application statistics | No | No | Yes |

Administrative reporting covers aggregate activity. Personal groups and individual learning histories are visible only to their owner.

## 4.1–4.3 · Accounts, invitations and sign-in

- **Account identity.** Use one stable user ID across devices and login methods. Keep invitations, sign-in identities and personal data separate from dictionary releases.
- **Manual invitations.** Administrators maintain an email allowlist, initially through command-line tools. They can invite, revoke an unused invitation, disable an account or restore access. Keep public self-registration disabled.
- **Lifecycle.** An invited address can activate once ownership is verified. Active accounts can sign in. Disabling an account ends access across devices and preserves its data. Support requests to delete an account and associated data under a documented retention policy.
- **Email and password.** Verify the invited email before activation. Support secure password setup, changes and recovery. Use an established authentication library for password hashing and verification.
- **Google.** Offer Sign in with Google using [OpenID Connect over OAuth 2.0](https://developers.google.com/identity/openid-connect/openid-connect). Require a verified invited email on activation. Apply the same permissions and invitation rules to both methods.
- **Account linking.** Require proof of control of both identities before linking. Never merge accounts solely because email strings match. Preserve the original profile, groups and history.
- **Session controls.** Support persistent sign-in across browser restarts, logout on this device and logout on all devices. Learning inactivity ends a learning session independently of authentication.

## 4.4 · Guest experience

- List all course languages, levels, vocabulary types and group names. Keep personal groups out of this catalog.
- Let administrators designate one demonstration group per populated language, level and vocabulary type. For French, which has a topic selector only, designate one topic group. The current collection therefore has four English demonstrations and one French demonstration.
- Mark restricted groups with a lock and an accessible label. Keep them selectable. Explain the limit and offer **Sign in** and **Continue as guest**. On successful sign-in, open the requested group.
- Suggested message — “Guests can practice one free group at each level. Sign in to practice all groups, save cards and track your activity.”
- Enforce access on the server for every release, including direct requests for cards, details, optional media and exports. Never send restricted content in guest payloads, static bundles or preloads. Clear private client state on logout. See [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).
- Exclude guest activity from account statistics, including after sign-in.

## 4.5 · Personal vocabulary groups

- Provide **My groups** and a default **Favorites** collection for each language with one-click membership toggling.
- Let users create, rename and delete their groups, edit descriptions and confirm deletion. Show name, optional description, language, card count and creation and modification dates.
- From a card, add it to one or several groups, create a group or remove membership. Allow different levels and vocabulary types in the same language. Prevent duplicate membership within a group.
- Reference stable course card IDs so corrections and enrichment carry through. Removing a membership or deleting a group preserves source cards, other memberships and history.
- Support the same shuffle, reveal, Next, IPA, examples, alternative meanings, external links, keyboard controls and activity tracking as course practice.

## 4.6 · Learning activity

| Measure | Counting rule |
| --- | --- |
| Visit | Count once when a signed-in learning session exceeds 60 seconds of active time and includes at least one reveal. |
| Session boundary | Start on interaction. After five minutes without interaction, start a new session on the next action. A refresh alone never starts another visit. |
| Active time | Count engaged foreground time. Exclude hidden tabs and detected idle time. Do not count overlapping tabs twice. |
| Cards revealed | Count each deliberate transition from a concealed answer to a revealed answer. Displaying, skipping, rerendering or retrying a request adds nothing. |
| Unique cards practiced | Count distinct stable card IDs within the selected period, across course and personal groups. |
| Active day | A local calendar day with at least one reveal, including short sessions. |

Make the duration and inactivity thresholds configurable. Engagement includes reveal, Next, opening details, changing decks and managing groups. Preserve reveals even when a session never qualifies as a visit. Record each reveal on its local day and attribute each qualified visit to its start day. Avoid duplicating a visit when filtering across several groups.

## 4.7 · Personal dashboard

- Show visits, total reveals, unique cards practiced, active learning time, active days and the last learning session.
- Offer today, yesterday, last 7, 30 and 365 days, and all time. Rolling windows include today and the preceding local calendar days in the learner's preferred timezone.
- Show daily reveals in a chart with an accessible text equivalent. Support language and level filters. Compute unique cards over the entire selected period.
- Optional follow-up metrics include current and longest streaks, average reveals per visit and average active time per visit.

## 4.8 · Profile and navigation

- Keep practice as the landing page. Provide one-action access to **My groups** and **Statistics**. Offer profile, settings and sign-out in the account menu.
- Allow changes to display name, verified email, linked login methods, preferred language, preferred English level and timezone. Preserve invitation controls during email changes. Display registration date and last visit.
- Restore the last available language, level and group across devices. Prioritize a group explicitly requested before sign-in. Fall back to the preferred available deck when a group disappears.
- Preserve responsive layouts, visible focus, keyboard navigation and accessible controls on desktop and mobile.

## 4.9 · Privacy, operations and release acceptance

Require HTTPS for deployed authentication, including LAN testing. Plan a trusted hostname and Google callback configuration before testing sign-in. Keep the reference lexicon, curated cards, account identities, memberships and activity logically separate. Collect only necessary personal information. Keep credentials, user records and private dictionaries outside Git. Support migrations and tested backup restoration on infrastructure portable between old-lenovo and AWS.

Verify the following on old-lenovo with test accounts and representative cards.

- [ ] Activate invited accounts through both login methods, link verified identities, recover a password and sign out across devices. Reject uninvited, revoked and disabled access.
- [ ] Exercise guest demonstrations, locked groups and return after sign-in. Verify direct requests cannot retrieve restricted data. Confirm signed-in users can practice all course groups.
- [ ] Create, rename and delete private groups, manage Favorites and verify persistence across devices. Check that a second account cannot read or change another learner's records.
- [ ] Verify one reveal at exactly 60 active seconds gives zero visits. At 61 active seconds it gives one. A five-minute idle gap starts a fresh session on interaction. Test refresh, background tabs and day boundaries.
- [ ] Reveal one card three times across course and personal decks. Verify three reveals and one unique card. Check daily totals, reporting windows, filters and timezone handling.
- [ ] Verify keyboard and mobile practice. Confirm updates to the application and dictionary preserve profiles, groups, confirmation markers and statistics. Restore a backup and verify the same data.

## Deferred scope

Public AWS hosting belongs to v0.5. Public registration, subscriptions, social features, leaderboards, group sharing, authoring new cards, AI-generated personal vocabulary, spaced repetition, proficiency scoring and native mobile apps remain outside v0.4.
