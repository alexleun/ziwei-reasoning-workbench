# Design — Project-authored clean-room baseline KB

## Source and work

`docs/kb/baseline_import.json` is the reproducible import request. It creates work
`BASELINE` under `docs/kb/sources/BASELINE.txt` with 3 sections:

- `PALACES` — 12 palace observation roles;
- `STARS` — 14 main-star generic structural associations;
- `CONCEPTS` — 6 reasoning/scope concepts (四化, 三方四正, 空宮借星, 時間層立極,
  天地人盤, 條件推理界線).

Each entry has a matching claim/quote line, line span and `review_status: draft`.
Assertions and inference rules are generated from the same lines with simple
structural conditions (`palace.*.main_stars` contains/not_empty) and generic conditional
outcomes. All are project-authored original summaries.

## Limits

- Generic traditional structural descriptions only; not a complete treatise and not
  expert-validated.
- No temporal-layer-specific rules yet; natal scope only.
- All baseline items remain `draft` until human/owner review.
- No third-party copyrighted material is imported or referenced.
