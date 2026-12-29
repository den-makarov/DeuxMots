# v0.4 technical design — accounts and personalization

Updated 2026-12-29. This implements the [requirements](accounts-and-personalization.md). Stage 1 is part of v0.3. Stages 2 and 3 are built, off by default and not deployed. The installer, backups and HTTPS proxy of stage 4 are built and tested without the real server, domain or Google. See [decisions](#decisions) for what is agreed.

## Summary

- Add a Go server for accounts and personal data. Keep the existing browser app, release format and `/api/v1` card contract.
- Keep dictionary releases read-only. Store users, groups and activity in a separate SQLite database outside the application folder.
- Build Google sign-in first, then email and password. Both ship in v0.4.
- Keep the public sample build static, with no accounts and no new dependencies.

## Starting point

| Today | Consequence for v0.4 |
| --- | --- |
| The API server has no HTTPS or sessions | Serve the account-enabled deployment through a production server behind HTTPS. |
| The updater replaces the whole `~/deuxmots-api` folder and stops on unexpected files | Personal data must live elsewhere, or an update would fail or delete it. |
| The server has no installed packages | A single Go binary keeps it that way. |
| Every request can name an older `release` | Access rules must apply to old releases too. |
| Card IDs come from source rows. No card or group ID changed across nine enriched and five base releases | Card IDs are safe references. Publishing now stops if one disappears or changes prompt. |
| Group IDs are derived from group titles | Renaming a source group can change its ID. Never use a group ID as the only reference to personal data. |
| The credits file links each source word and names most of the private vocabulary | Guests must receive a reduced version. See [guest access](#guest-access). |

## Technology

| Part | Choice | Reason |
| --- | --- | --- |
| Server | Go standard library `net/http` | Built-in routing, templates and [cross-origin request protection](https://pkg.go.dev/net/http#CrossOriginProtection). |
| Google sign-in | [go-oidc](https://pkg.go.dev/github.com/coreos/go-oidc/v3/oidc) with `golang.org/x/oauth2` | Verifies Google's signed identity token. The server must check the nonce itself. |
| Passwords | Argon2id from `golang.org/x/crypto` | Established hashing code. Never written here. |
| Database | SQLite in WAL mode through [modernc.org/sqlite](https://pkg.go.dev/modernc.org/sqlite), a driver without C code | Enough for a small invited group and simple to back up. |
| HTTPS | A small Go proxy with [CertMagic](https://github.com/caddyserver/certmagic) in front of the server on `127.0.0.1` | Obtains and renews certificates. Complete Caddy brought unused libraries with known, unfixed vulnerabilities. |
| Browser | Existing plain JavaScript modules | No frontend framework or build step. |

**Why not only Python?** It was suggested because Django includes the most ready-made account features, and the existing tools are in Python. The dictionary tools stay in Python. They run on the publishing computer and share only the release files with the server.

| Language | For | Against |
| --- | --- | --- |
| **Go, chosen** | The project owner can review it. One file to install, with no Python version or package setup on the server. Few dependencies | Sessions, invitations and later password recovery need more of our own code and tests |
| Python with Django | Most complete account features | Heavier deployment and less familiar to the reviewer |
| Rust | Strong safety checks and a good learning subject | Nobody on the project could review security code with confidence yet. Better tried first on a small separate tool |

Go gives up Django's ready-made recovery and linking pages. Building Google sign-in first delays that cost until stage 8. Before stage 8, compare writing password sign-in with staying on Google only.

## Structure

```mermaid
flowchart LR
    B[Browser] -->|HTTPS| C[HTTPS proxy]
    C --> D[Go server on localhost]
    D -->|read only| R[Dictionary releases]
    D -->|read and write| U[(User database)]
    D -->|sign-in| G[Google]
    A[Admin command line] --> U
```

New code goes in `server/` as one Go module with small packages: `catalog` for release access, `account`, `library` for personal groups, and `activity`. The binary contains the pages, database migrations and admin commands. `catalog` repeats the checksum and format checks of `verify_release`, and shared test releases keep both versions in agreement. The Python API server stays for local previews and rollback.

| Location on the server | Content | On update |
| --- | --- | --- |
| `~/deuxmots-api/` | Application and current release | Replaced |
| `~/.local/share/deuxmots/` | User database and backups | Never touched by the updater |
| `~/.config/deuxmots/` | Google settings and the demonstration groups, readable by the owner only | Never touched by the updater |

## Data model

All times are stored in UTC. User IDs are random UUIDs.

| Table | Main fields | Rules |
| --- | --- | --- |
| `User` | `id`, `display_name`, `is_active`, `created_at` | Email is an attribute, never the identity. Administrators use the command line, so no admin flag is needed yet. |
| `Invitation` | normalized `email`, `status`, `user`, dates | `pending`, `accepted` or `revoked`. One row per email. |
| `Identity` | `user`, `provider`, `subject`, `email`, `verified_at` | Unique per provider and subject. Google's permanent [`sub` value](https://developers.google.com/identity/openid-connect/openid-connect) is the subject. |
| `Session` | hash of a random token, `user`, `created_at`, `expires_at`, `last_seen_at` | Only the hash is stored, so a copied database cannot be used to sign in. |
| `Profile` | `user`, `timezone`, preferred language and level, last language, level and group | Last group is a hint with a fallback. |
| `Group` | `id`, `owner`, `language`, `name`, `description`, `is_favorites`, dates | One Favorites group per owner and language. |
| `Membership` | `group`, `card_id`, `added_at` | Unique per group and card. Language must match. |
| `LearningSession` | `id`, `user`, `started_at`, `last_activity_at`, `counted_until`, `active_ms`, `local_day`, `qualified_at` | One open session per user, shared by all tabs and devices. |
| `Reveal` | client-generated `id`, `user`, `session`, `card_id`, `language`, `level`, `source_group`, `revealed_at`, `local_day` | A repeated `id` is ignored, so retries never double count. |
| `AuditEvent` | `actor`, `action`, `target`, `created_at` | Records invitations, access changes and linking. |

`card_id` is text, not a database link, because dictionary releases are separate files. When a card is missing from the current release, its memberships and history stay. The group shows how many cards are unavailable, and they return if the card does.

A release check compares the new and previous IDs before publication. It stops if any ID disappears or its prompt changes, unless the change is explicitly accepted.

## Sign-in and invitations

1. An administrator adds an email address with a command. No public registration exists.
2. The person opens the site and chooses **Continue with Google**.
3. The server accepts a new account only if Google reports the email as verified and a pending invitation matches it.
4. The Google `sub` value is saved. Later sign-ins use it, even if the email changes.

Important rules:

- Use the authorization code flow with state, nonce and PKCE. Check the token's issuer, audience, expiry and nonce.
- One function creates accounts, and it always requires a matching invitation. Every sign-in method uses it.
- Matching emails alone never link accounts. Linking starts from a signed-in profile and requires recent re-authentication.
- Request only `openid`, `email` and `profile`. Do not store Google access tokens.
- Uninvited, revoked and disabled people see the same neutral message.
- Limit repeated sign-in, recovery and invitation attempts. Sign-in allows 20 requests per address in 10 minutes.
- With accounts on, the server listens only on `127.0.0.1`, so the HTTPS proxy cannot be bypassed.
- Google is contacted on the first sign-in. Practice still starts when Google is unavailable.

The email and password phase adds mandatory email verification, password setup, change and recovery. It needs a mail service. Recovery messages never reveal whether an address has an account.

**Sessions.** Use a random 256-bit token with a 30-day sliding expiry, and issue a new one at every sign-in. Cookies are `Secure`, `HttpOnly` and `SameSite=Lax`. Logout on all devices deletes that user's sessions. Disabling an account deletes them and rejects its next request.

**Administration.** Commands are `invite`, `revoke-invite`, `disable-user`, `restore-user`, `delete-user`, `list-users` and `stats`. The `stats` command prints totals only. There is no web administration in v0.4.

## Guest access

The server decides access for each request. The interface only reflects that decision.

| Resource | Guest | Signed in |
| --- | --- | --- |
| Catalog with group titles | Yes, with `access: open` or `locked` and internal review fields removed | Full |
| Cards of a demonstration group | Yes | Yes |
| Cards of any other group | `403` with `sign_in_required` | Yes |
| Card details and media | Only for demonstration cards | Yes |
| Complete dictionary file for static hosting | Never served | Never served |
| Credits file | Only sources used by demonstration cards | Full |
| Older releases | Same rules as the current release. A card that was in a demonstration group of an older release stays open there | Same rules |

Demonstration groups are listed in a small configuration file, one per language, level and type. The server checks at startup that each entry exists. A missing entry leaves that branch fully locked and logs an error. Two groups for one branch stop the server. Group IDs depend on titles, so check the list after renaming a group.

Guests receive an explicit list of catalog and card fields, so a new field stays private until it is added. If the session cannot be checked, the server refuses the request.

The reduced credits page keeps the general notices and the Wiktionary links of words on demonstration cards. Links to single tatoeba.org sentences are left out, because a release does not record which card uses them. Guests see the general Tatoeba credit. Record the link per card before the v0.5 internet release.

Locked groups show a lock with an accessible label. Selecting one offers **Sign in** and **Continue as guest**. After sign-in the server returns to the requested group. The return address accepts only known group IDs, to prevent redirects to other sites.

## API

Existing read routes keep their format. All new routes require sign-in. Changes from other sites are rejected by the cross-origin protection and `SameSite` cookies.

| Route | Purpose |
| --- | --- |
| `GET /api/v1/me` | Sign-in state, profile and preferences |
| `PATCH /api/v1/me` | Display name, timezone and preferences |
| `GET, POST /api/v1/my/groups` | List or create groups |
| `PATCH, DELETE /api/v1/my/groups/{id}` | Rename, describe or delete |
| `GET /api/v1/my/groups/{id}/cards` | Cards from the current release, in the usual card format |
| `PUT, DELETE /api/v1/my/groups/{id}/cards/{cardId}` | Add or remove a card. Safe to repeat |
| `GET /api/v1/my/memberships?card=...` | Groups that contain a card |
| `POST /api/v1/activity` | Batch of reveals and active time |
| `GET /api/v1/my/stats?range=...&language=...&level=...` | Dashboard figures |

Every query starts from the signed-in user. Another person's group returns `404`, so its existence is not revealed. Personal responses use `Cache-Control: no-store`.

## Activity tracking

The browser reports what happened and the server applies the counting rules.

- **Reveal.** Send once when an answer changes from hidden to shown. Clicking **Reveal** again on an open card sends nothing.
- **Active time.** Count while the page is visible and the learner has interacted within the last 60 seconds. This idle limit is a proposed default and is configurable. Send it about every 15 seconds, on each reveal and when the page is hidden.
- **Overlapping tabs and devices.** The server adds only time after `counted_until`, up to the current server time. Two tabs open together therefore count once, and a browser cannot claim future time.
- **New session.** The first interaction more than five minutes after `last_activity_at` starts one. Loading or refreshing a page sends no activity.
- **Visit.** Set `qualified_at` once, when a session has more than 60,000 ms of active time and at least one reveal. It counts on the day the session started.
- **Days.** Save `local_day` using the profile timezone at the time of the event. A later timezone change does not rewrite history.
- **Connection loss.** Keep unsent events in memory and retry. Study never waits for tracking. Events are lost if the page closes while offline.

Statistics are calculated from the saved rows with indexes on `user` and `local_day`. Unique cards are counted over the whole selected period, not added up by day. Summary tables are unnecessary at this size.

## Browser changes

- Add `src/account.js`, `src/library.js`, `src/activity.js` and `src/stats.js`. Load them only for the account-enabled server.
- Reuse the current deck, reveal and shuffle code for personal groups by adding a second card source beside `src/provider.js`.
- Sign-in, recovery and linking pages are plain server-rendered pages that work without the practice app.
- The daily chart is a small inline SVG with a data table as its text equivalent.
- On logout, clear cached cards and personal state, then reload as a guest.
- Send a strict content security policy and allow scripts only from the site itself.

## Hosting and HTTPS on the LAN

Google [requires HTTPS and a real domain name](https://developers.google.com/identity/protocols/oauth2/web-server) for sign-in addresses. Raw IP addresses are rejected, and only `localhost` is exempt. Development on one computer can start without a decision. LAN testing cannot.

| Option | Advantages | Disadvantages |
| --- | --- | --- |
| **A. Own domain, recommended** | Works on any device at home without extra software. The same name can move to AWS in v0.5 | Yearly domain fee. DNS provider access for certificates. Some routers block public names that point to local addresses |
| **B. Tailscale** | No domain needed. HTTPS is managed and access stays private | Each learner's device needs Tailscale. The [machine name becomes public](https://tailscale.com/kb/1153/enabling-https) in certificate logs. A new address is needed for v0.5 |

Option A is agreed. Register the domain or host its DNS in Amazon Route 53, and use free Let's Encrypt certificates. The proxy proves ownership through a temporary DNS record, so old-lenovo is never exposed to the internet. Its AWS key can change only `_acme-challenge` records in that one zone. See the [setup guide](https-setup.md).

Google's [Testing status](https://support.google.com/cloud/answer/15549945) allows 100 listed test users. According to Google, apps that request only basic profile information are exempt from the test-user list and the seven-day expiry. The invitation check, not Google's list, is therefore the real access control.

## Updates, backup and recovery

1. Back up the user database with SQLite's backup function, not a file copy.
2. Install the new binary and release in a separate folder.
3. Apply database migrations.
4. Switch the service and check sign-in, catalog and a restricted request.
5. On failure, restore the previous application and, if a migration ran, the backup.

Migrations must work with the previous application version where possible, so rollback does not lose new activity. Take a daily backup, keep 30 and store a copy on another computer. Backups contain personal data, so restrict access to them. Test restoration before inviting anyone.

Deleting an account removes its profile, groups, activity and sign-in links at once. If the database is busy, the command says that traces stay in its files until the server restarts. Copies in backups expire within 30 days. The deletion log keeps only the random user ID.

## Delivery order

Each stage is a separate pull request with tests.

| Stage | Result | Requirement |
| --- | --- | --- |
| 1, done | The Go server returns the existing catalog, cards and media in identical responses | Base |
| 2, built | Users, invitations, admin commands and Google sign-in, tested on `localhost` | 4.1–4.3 |
| 3, built | Guest rules, demonstration groups and the reduced credits file | 4.4 |
| 4 | Installer, HTTPS, backups and a restore drill on old-lenovo | 4.9 |
| 5 | Favorites and personal groups | 4.5 |
| 6 | Profile and synchronized preferences | 4.8 |
| 7 | Activity tracking and dashboard | 4.6–4.7 |
| 8 | Email and password, recovery and account linking | 4.2–4.3 |
| 9 | Full acceptance checklist on old-lenovo | 4.9 |

Stage 3 must be complete before the account-enabled server is reachable by other people.

Before the server is reachable from the internet in v0.5, also:

- Limit connections in the HTTPS proxy and memory for both services.
- Run the application as its own user. It now runs as a person who can use `sudo` and whose folder contains the proxy's setup script.
- Check Go libraries for new vulnerabilities on a schedule, not only when code changes.

## Testing

- **Compatibility.** Compare Go and Python API responses for every group in a release.
- **Access.** Request every route as guest, learner, disabled learner and other learner. Include old releases, details, media and the credits file.
- **Sign-in.** Use a fake Google provider in CI. Cover uninvited, revoked, unverified and matching-email cases, and wrong state, nonce, issuer and audience.
- **Counting.** Use a controlled clock for 60 and 61 seconds, five-minute gaps, midnight, daylight saving changes, two tabs and repeated events.
- **Data safety.** Run migrations on a populated database, then restore a backup and compare it.
- **Browser.** Check keyboard use, narrow screens and logout on Chromium and WebKit.

CI uses the public samples and invented users only. Go tests and `go vet` run as a separate job. `govulncheck` checks the outside libraries. The static sample build and its checks do not need Go.

## Decisions

| # | Question | Outcome |
| --- | --- | --- |
| 1 | Server language | Agreed. Go |
| 2 | Sign-in order | Agreed. Google first, email and password in stage 8 |
| 3 | Address and certificates | Agreed. Own domain on AWS with Let's Encrypt. The cheapest suitable name is enough for now and may change with the product |
| 4 | Demonstration groups | Agreed. One familiar, complete group per English level and one for French, chosen by the project owner. The list is kept private |
| 5 | Service that sends verification and recovery emails | Deferred to stage 8. Amazon SES is a natural candidate with AWS |

The target server is 64-bit Intel or AMD Linux. Still to check: whether the home router accepts a public name with a local address, and Google's current rules at the time the client is registered.
