# Dictionary tools and distribution

Follow the [root guide](../AGENTS.md) and [dictionary workflow](../docs/dictionary-workflow.md).

- Use four spaces, snake_case, pathlib and explicit UTF-8 for text files.
  Keep argument parsing and filesystem writes separate from transformations.
  Make input roots explicit. Default to public samples.
- Keep CSV validation and static generation in `build_dictionary.py`, staging
  and immutable publication in `dictionary.py`. Keep `api_server.py` aligned
  with the shared Go learner API. Test both consumers after format changes.
- Preserve language-scoped IDs, previous values, source licenses, attribution
  and review decisions. Verify evidence before claiming accuracy or ranking.
  Keep drafts, source checks and publication separate. Do not reset a queue
  or replace curated data to resolve a mismatch.
- Keep private inputs and derived data under ignored `data/private` or
  `data/local`. Build packages from explicit file lists. Validate before
  switching releases. Test failed updates with temporary paths and confirm
  that previous releases and account data survive.
- In shell scripts match the declared interpreter, quote expansions, check
  destinations before writes and propagate failures to the caller.
