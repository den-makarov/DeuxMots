# Application design

See the [project roadmap](../ROADMAP.md) for milestone status and publication priorities.

## Planned v0.4 extension

The [accounts and personalization requirements](accounts-and-personalization.md) extend the private deployment after v0.3. Signed-in learners will retain preferences, personal groups and activity across devices. Guests will see the course catalog with limited practice access. The session-only behavior below still applies to the current application and standalone public samples.

## Product decision — 2026-12-16

DeuxMots practices only the words and phrases in the previous private collection, with the same
references, group titles, group order, membership and within-group order. That collection defines
the curriculum. The local Wiktionary database supplies richer content for those existing cards:
meanings, translations, examples, grammar, IPA and pronunciation recordings. Importing the large
dictionary does not expand the practice vocabulary or create groups.

Combine the strongest suitable material from both sources field by field. Keep useful existing
content; fill gaps and accept improvements when they match the intended sense and learner level.
Neither source wins automatically. Preserve the previous value and the reason for each accepted
change. Ambiguous or missing dictionary results leave the existing playable card usable.

The previous private deployment record identifies the input directory. A local preview now
preserves the selected baseline with incremental reviewed additions. Per-card results and
coverage stay in ignored storage. CSVs remain authoritative until explicit cutover.
See the [merge and verification workflow](dictionary-workflow.md#local-merge-and-release-verification).

## Current implementation

The static CSV application remains the default and the existing deployment remains in place.
Opt-in tooling supports a separate curated database, audited decisions, immutable API/static
releases and optional details/audio. The migrated public sample has 20 playable cards in six
groups, with no accepted upstream enrichment. No private collection cutover is claimed.

The local reference database is now real and queryable: 4,209,985 English/French entries from
both Wiktionary editions, with examples and pronunciation metadata where available. Audio
references are present; recordings have not yet been downloaded. See the [local proof](wiktapi-proof.md)
and [reference workflow](lexicon-reference.md) for measured coverage and resource use. These
aggregate counts do not establish coverage or alignment for the private collection.

## English levels and vocabulary types

**Navigation:** Language → Level → Vocabulary type → Group → Card.
The current English course is **Pre-intermediate → Words**. Preserve every existing
unit, title, position, membership and displayed card reference in this branch. A multiword
prompt already in Words stays there. Future courses are added through explicit publication.

| English level, in display order | Words | Collocations | Idioms | Phrasal verbs |
| --- | --- | --- | --- | --- |
| Elementary | Reviewed in private preview | Planned | Planned | Planned |
| Pre-intermediate | Existing units | Planned | Planned | Planned |
| Upper-intermediate | Reviewed in private preview | Planned | Planned | Planned |
| Advanced | Reviewed in private preview | Planned | Planned | Planned |

Each populated cell has its own ordered groups. Levels describe course difficulty and types
describe what the learner wants to practice. A learner can start at any published level.
The four labels are course names, with no implied certification or prerequisite tests.
French retains its existing Language → Topic → Card path.

### Private local review

The separate private-review preview adds Elementary, Upper-intermediate and Advanced
under Words. Each review group has an ordered list of batch IDs. The level and original
unit determine group membership. Card IDs take the form `en:<level>:<source-id>`.
CSV order is retained in the API and static data. Practice shuffles the whole selected group across all its internal batches.
Review groups count all drafts, including prompts with missing answers. The preview labels
drafts and distinguishes suggested fields, local checks and network research on reveal.
Each context draft carries the original fields for stale-data checks. The preview shows its
primary meaning on reveal, followed by a separate list of alternative senses. Each alternative
keeps its own English definition, optional part of speech, French equivalent and example.
Missing details stay empty. Provenance, model rankings and editorial records remain private.
Practice coverage stays separate from review counts. Review mode cannot accept or publish edits.

### Choosing a deck

- Show only branches with playable cards. With one available level or type, show its name
  in the practice caption and skip the extra selector. Today, learners can still choose a
  group immediately. The planned cells above are for editors only.
- Start in English → Pre-intermediate → Words → first available unit. Adding Elementary
  earlier in the menu must not change the startup deck. If the preferred branch is absent,
  use the first playable branch in published order.
- When changing level, keep the chosen type if available. Otherwise prefer Words, then the
  first available type. On a level or type change select the first playable group in that
  branch. Returning from French selects the English default. Reload clears session choices.
- With more than ten playable groups, choose a range of up to ten by its numbers and first topic. Changing ranges selects the first group in the range. Changing language, level or type returns to the first range.
- Keep the selectors keyboard accessible and stack them on narrow screens. Changing any
  selection stops playback, conceals the answer and resets the deck. Ignore stale responses
  from previous selections. Shuffle only within the selected group.
- For example, if a learner moves from Pre-intermediate → Idioms to Advanced and Advanced
  only has Words, show Advanced → Words and its first group. Never show the previous idiom
  while loading the new group.

The [curriculum model](dictionary-design.md#english-curriculum-model) defines how groups,
cards and release metadata fit together. The API and static UI display the current course above the unit title.
Only choices with multiple playable options require additional selectors.

## Collection and ordering

Capture the selected CSV bytes, checksums, source-row order and the exact current builder output
before merging. Preserve all source rows, including incomplete records, suppressed duplicates,
original metadata and explanations omitted from the learner payload. Keep mappings for both
languages. Namespace internal identities by collection and language; displayed references stay
unchanged. English units and French topics retain their existing structure; chapter stays internal.

Group order follows the existing builder's first occurrence order, and entries retain source order
within each group. Store both explicitly. Do not alphabetize, rank by dictionary frequency, rename
or rebalance groups during this migration. Preserve current duplicate selection and memberships;
matching several cards to the same lexical entry must not merge their identities.

Practice still shuffles each selected group without replacement, as it does today. Stored order
controls catalog/export parity and initial group selection; it does not change the existing random
practice sequence. Default to English and its first available group. Changing language selects its
first available group; changing language or group resets the deck and hides the answer. Reloading
clears session state. No accounts, scores or persistent learning history are introduced.

## Combining learning content

The [dictionary merge specification](dictionary-design.md#private-collection-merge-policy) defines
alignment, evidence and review requirements. The resulting card has one coherent primary meaning
with matching supporting fields, plus optional accepted alternatives.

| Content | Target behavior |
| --- | --- |
| Meaning | Keep the intended private-collection sense. Accept a clearer, accurate explanation if warranted; show other useful senses only as labeled alternatives. |
| Translation | Keep the equivalent for that sense, including gender, register and approximate-equivalence notes. Validate any replacement against context. |
| Examples | Select a natural, understandable example demonstrating the same sense and form. Keep a useful existing example; accepted additional examples appear in details. |
| IPA | Preserve valid existing IPA; fill or correct it from evidence for the actual prompt and dialect. Do not present lemma IPA as an attested phrase or inflected-form pronunciation. |
| Voice | Not planned since 2026-12-28. Learners use the dictionary links or browser read-aloud. The player remains available for an optional verified local recording and stays hidden otherwise. |
| Grammar | Add useful POS, gender, inflection or usage information only when it belongs to the selected sense/form. |

The current Pre-intermediate English course uses an English prompt, English meaning
and example, and a French equivalent. French mode remains beginner-oriented: a French prompt,
English equivalent/explanation, and a French example where available. Existing useful English and
French explanations remain available. The edition providing a gloss is distinct from the language
of the word; foreign-language glosses must not be silently placed in English fields.

## Card interaction and accessibility

Show the prompt, available IPA and a labeled pronunciation button before reveal. Reveal shows
the primary meaning, translation and example; optional details expose accepted extra examples,
alternative senses, grammar, pronunciation variants and source attribution. Concealed answers
and their details must stay concealed from both visual and assistive-technology users.

Keep reveal/next behavior, keyboard shortcuts, visible focus and responsive layout. Pronunciation
buttons have accessible names identifying language/dialect; playback starts only on request.
Stop audio when moving cards or groups, and allow only one recording at a time. Playback failure
shows a small retryable status while keeping the card usable; it must not reveal or advance a card.
Do not silently replace missing recordings with speech synthesis. Keep existing Oxford/Larousse
links, including selected French entry URLs, but show Oxford links for single words only. Label retained draft content accurately; acceptance
of one field does not mark the whole card linguistically reviewed.

## Data flow and availability

Use the existing private collection to bootstrap the curated DeuxMots database. A local enrichment
job reads the pinned reference snapshot through WiktApi and, where required, read-only SQLite/raw
source evidence. The current WiktApi word response omits entry-level POS, so that response alone
cannot establish a sense match. The curated store owns stable groups, cards, accepted selections,
original values and provenance; the lexical database remains an independently replaceable source.

Publish the selected collection as an immutable content release. The browser receives small,
release-pinned group payloads through the stable DeuxMots API. It never downloads the lexical
database or depends on live WiktApi queries during practice. Download only accepted audio assets
and serve them locally with the release. Generate the API data and a usable static rollback
package from the same release, including accepted content, audio and attribution.

Ignore stale responses after fast group switches; never mix releases. Loading/error states hide
stale cards and offer retry without trapping selectors. Apply bounded retries for transient API
failures; loaded groups remain usable from memory. Missing optional details or audio cannot
invalidate a card. An expired release requires explicit reload. The [migration plan](wiktapi-migration-plan.md)
specifies response schemas, error codes, retention and outage behavior.

## Privacy, cutover and acceptance

Public samples remain all ordinary command defaults. Private selection is explicit, and private
inputs, source mappings, review queues and releases remain outside tracked files and public reports.
Only the intended private release is exposed to its learners. Tests use synthetic/public fixtures
and do not require internet access or the full lexical database.

Before cutover, CSVs remain authoritative. Detect changed rows by checksum, reconcile concurrent
editorial changes, synchronize once more and verify baseline parity. After explicit cutover, the
curated database becomes authoritative and CLI edits preserve identities and audit history; CSVs
become interchange exports. See the [workflow](dictionary-workflow.md).

Acceptance requires all selected source rows audited, zero unintended changes to references,
prompts, groups, order or memberships, and every previously playable card still playable. Report
retained, filled, corrected, ambiguous, unavailable and rejected outcomes by field, separately
from raw matches. Measure private-collection coverage before setting enrichment targets. Publish
only accepted additions/replacements with sense/form alignment and reuse evidence. Incomplete
rows may become playable only through explicit acceptance within their existing group.

Validate both languages, shuffling, keyboard access, mobile layout, request races, API outages,
optional-media failures, and equivalence of API/static releases. Local proof does not replace
Linux/LAN deployment, playback and restore checks. Keep the existing deployment working until
those gates pass; replacing it requires explicit authorization. General dictionary browsing,
vocabulary expansion and new grouping are outside this change.
