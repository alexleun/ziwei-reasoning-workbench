# Proposal — Add project-authored clean-room baseline KB

## Why

The clean-room repo intentionally removed third-party copyrighted corpora, leaving only
a single synthetic demo entry/assertion/rule. The owner wants a usable non-empty
baseline for private review without restoring copyrighted sources or claiming expert
validation.

## What changes

- Import a project-authored baseline source (`BASELINE`) via the BYO importer:
  12 palace overview entries, 14 main-star entries, 6 reasoning-concept entries,
  26 assertions and 26 inference rules (plus the existing demo item).
- All baseline content is `review_status: draft`, generic/conditional, and explicitly
  not human-expert reviewed; no third-party source text is copied.
- Rebuild the clean-room index and add tests asserting baseline counts/draft status and
  searchability.
- Update KB/README/report documentation with baseline scope and limits.

## Out of scope

- No third-party copyrighted texts, verbatim passages or derived corpus.
- No human-expert validation claim, accuracy claim or public release.
- No complete traditional treatise; this is a small generic structural seed.
