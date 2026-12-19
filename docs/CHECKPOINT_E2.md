# CHECKPOINT E #2 — Gold-Test block 2 (charts 26–50 of the frozen sample)

Date: 2026-12-15
Branch: `step/S5-gold-test`
Scope: the second 25 charts of the frozen Gold-Test sample
(`artifacts/sample_gold_test.json`, `frozen: true`, indices 26–50).
No label of this block has been committed yet; this document is the review record
that precedes the commit.

## 1. Charts processed and their IDs

| # | image_id | sample date | label date | day_type (label) | conf | events |
|---|----------|-------------|------------|------------------|------|--------|
| 26 | 9226c8aeee9a | 2026-06-15 | 2026-06-15 | trend_reversal_to_bear | 0.60 | 21 |
| 27 | 62153b729500 | 2026-06-12 | 2026-06-12 | trading_range_bull_breakout | 0.70 | 18 |
| 28 | f8c43f83a73d | 2026-06-11 | 2026-06-10 | trend_reversal_to_bull | 0.70 | 23 |
| 29 | 1e1e44d7c2e3 | 2026-06-10 | 2026-06-09 | trend_reversal_to_bear | 0.60 | 22 |
| 30 | 7dcc1ae33dc1 | 2026-06-09 | 2026-06-09 | trend_reversal_to_bull | 0.55 | 21 |
| 31 | 61527045af90 | 2026-06-08 | 2026-06-08 | trend_reversal_to_bear | 0.70 | 15 |
| 32 | 7b897fb9eae8 | 2026-06-07 | 2026-06-05 | spike_and_channel_bear | 0.70 | 9 |
| 33 | 4f04ec01589e | 2026-06-04 | 2026-06-03 | bull_trend_from_open | 0.80 | 22 |
| 34 | dc392f6aaeb1 | 2026-06-03 | 2026-06-03 | spike_and_channel_bear | 0.70 | 9 |
| 35 | 85a3ea59533c | 2026-06-02 | 2026-06-02 | bull_trend_from_open | 0.55 | 25 |
| 36 | e85595c17242 | 2026-06-01 | 2026-05-29 | trend_reversal_to_bear | 0.55 | 10 |
| 37 | 4a9bf4c597d0 | 2026-06-01 | 2026-06-01 | bull_trend_resumption | 0.60 | 22 |
| 38 | 68ee3cb24076 | 2026-05-28 | 2026-05-28 | bull_trend_resumption | 0.65 | 23 |
| 39 | b3571500186a | 2026-05-27 | 2026-05-27 | trading_range | 0.75 | 27 |
| 40 | 8a3747cf23d0 | 2026-05-27 | 2026-05-26 | broad_bear_channel | 0.50 | 25 |
| 41 | 507203335b16 | 2026-05-27 | 2026-05-22 | trading_range | 0.80 | 15 |
| 42 | 5528b0a5bf78 | 2026-05-21 | 2026-05-21 | trading_range_bull_breakout | 0.70 | 19 |
| 43 | f7e64373be98 | 2026-05-20 | 2026-05-20 | spike_and_channel_bull | 0.75 | 6 |
| 44 | 0530de2852c0 | 2026-05-19 | 2026-05-19 | trading_range | 0.65 | 16 |
| 45 | 6fdc669c3c58 | 2026-05-18 | 2026-05-15 | trading_range | 0.65 | 9 |
| 46 | cfadf38b6cae | 2026-05-18 | 2026-05-18 | broad_bear_channel | 0.60 | 8 |
| 47 | 57c8f535f34b | 2026-05-14 | 2026-05-14 | bull_trend_resumption | 0.75 | 13 |
| 48 | 756e789bb499 | 2026-05-13 | 2026-05-13 | small_pullback_bull_trend | 0.75 | 12 |
| 49 | 6f9ec268edd2 | 2026-05-12 | 2026-05-12 | trend_reversal_to_bull | 0.70 | 16 |
| 50 | 86c3b3034dac | 2026-05-11 | 2026-05-11 | spike_and_channel_bull | 0.65 | 13 |

Labels written by this block: 18 new charts (26–30, 33, 35, 37–42, 44, 47–50).
Charts 31, 32, 34, 36, 43, 45, 46 already had labels from earlier review rounds and
were **not** touched (7 charts). Block 2 is therefore 25/25 covered.

## 2. Labeling decisions and corrections

- All 18 new labels were produced through the sanctioned path only:
  `brooks extract-batch` (prompt v3) → hand-written compact response →
  `brooks write-response` (strict validation, 0 rejections) →
  `brooks extract --fill-only` (deterministic conversion). No response or label
  file was hand-edited.
- Day-type disagreements with the frozen sample's `day_type` field were recorded
  as my own honest read, not copied. Examples:
  - 26 `9226c8aeee9a`: sample `bull_trend_from_open`, label `trend_reversal_to_bear`
    (morning bull trend, PM bear channel to the close).
  - 38 `68ee3cb24076`: sample `bear_trend_from_open`, label `bull_trend_resumption`
    (huge bull BO at bar 9, new ATH into the close).
  - 50 `86c3b3034dac`: sample `broad_bull_channel`, label `spike_and_channel_bull`
    (title and structure both say spike + bull channel).
  The sample's `day_type` field is a **stratification prior derived at sampling
  time**, not ground truth; it is not reliable enough to override the chart.
- Anchor/index convention (fixes an inconsistency I introduced in the first six
  labels of this block, see §4.2): `n_bars_visible = 78` and every
  `bar_index_hint` inside `0..77`, matching the pre-existing v3 labels in the
  corpus. Indices count from the 9:30 ET session open; for charts whose axis
  starts at 9:45 the first visible bar is therefore index 3.
- Insets (daily/HTF charts inside the screenshot) are recorded as one
  `unmapped` event with the verbatim inset caption, never as session events.
- "Triple top/bottom" wording has no enum id; it is recorded as `unmapped` with
  the verbatim wording, per the prompt's enum rule.

## 3. Clean / quarantined counts

- `brooks extract --fill-only`: `scanned=312 labeled=240 skipped=72 pending=0
  quarantined=0 valid_rate=1.00` (skipped = gold/reviewed labels kept).
- `artifacts/labels/`: 281 label files.
- Block 2 quarantine count: **0**.

## 4. Ambiguous / unresolved cases

### 4.1 Date duplication in `artifacts/manifest_batch1.json` (BLOCKING for gold dates)

The manifest contains the **same image content under two different filename
dates** for 26 of the 95 Gold-Test charts. The extractor stores the date of the
first matching manifest record, which is arbitrary w.r.t. the true session.
In block 2 this produced 8 date disagreements (5 of them in labels written by
this block, 3 pre-existing):

| # | image_id | candidates in manifest | label date | sample date |
|---|----------|------------------------|-----------|-------------|
| 28 | f8c43f83a73d | 2026-06-10, 2026-06-11 | 2026-06-10 | 2026-06-11 |
| 29 | 1e1e44d7c2e3 | 2026-06-09, 2026-06-10 | 2026-06-09 | 2026-06-10 |
| 32 | 7b897fb9eae8 | 2026-06-05, **2026-06-07 (Sunday)** | 2026-06-05 | 2026-06-07 |
| 33 | 4f04ec01589e | 2026-06-03, 2026-06-04 | 2026-06-03 | 2026-06-04 |
| 36 | e85595c17242 | 2026-05-29, 2026-06-01 | 2026-05-29 | 2026-06-01 |
| 40 | 8a3747cf23d0 | 2026-05-26, 2026-05-27 | 2026-05-26 | 2026-05-27 |
| 41 | 507203335b16 | 2026-05-22, 2026-05-27 | 2026-05-22 | 2026-05-27 |
| 45 | 6fdc669c3c58 | 2026-05-15, 2026-05-18 | 2026-05-15 | 2026-05-18 |

Independent evidence for the 2026-05-27 cluster: charts 39, 40 and 41 are three
different screenshots of **the same session** (each references "Friday May 22nd"
as the prior high and "yesterday's low" from 05-26); the sample dates all three
as 2026-05-27, and chart 39 already carries that date. Charts 40 and 41 are
therefore mis-dated by the extractor.

The same defect exists in block 1 (8 further charts, e.g. 46a4b17701fd,
181fcdcbaae8, 07c8c16ebfa4, fa898e2e9764). Total across the 95 gold charts: 16
label dates differ from the sample date, 26 charts have duplicate manifest dates.

`date_align` does **not** flag these, because both candidates are valid trading
days. Only the two weekend candidates (`74b07ffbe6c9`, `eb744a59b92e`) are
currently flagged ambiguous.

Proposal (needs your decision, one ADR):
- **(a) cheap deterministic filter, no ADR needed if you agree it is a bug fix):**
  when an image_id has several manifest dates, drop candidates that are not
  trading sessions in the broker calendar (kills 2026-06-07 above).
- **(b) ADR-018 "date disambiguation by anchor matching":** for the remaining
  ties, score each candidate date against the real US500 M5 series using the
  label's own anchors (`open_dir_first_hour`, `day_close_vs_open`,
  high/low position) and pick the best match; record the score in
  `date_inventory` so the decision is auditable. Cross-instrument caveat of
  ADR-015 still applies, but for a two-way date choice the direction/position
  signature is discriminative.
- **(c) or:** you tell me the correct dates for the 8 (16) items and I apply them
  through the existing `--date-overrides` input (ADR-017 Option A).

I did not change any date: label dates stay as extracted, and no override was
applied while waiting for this decision.

### 4.2 Defect I found and fixed in my own work (recorded per AGENTS.md)

The first six block-2 labels (26–31, 33) were written with
`n_bars_visible = 84` and some indices > 77, which is outside the corpus
convention and outside the 78-bar RTH window. I corrected the six responses,
re-ran them through `brooks write-response --replace`, deleted **only those six
just-created unreviewed label files** (no history entry existed) and re-ran
`extract --fill-only`. Verified afterwards: `n=78`, all indices in `0..77`.
No reviewed/gold label was touched.

### 4.3 Low-confidence day types (review focus)

| # | image_id | day_type | conf | why uncertain |
|---|----------|----------|------|----------------|
| 30 | 7dcc1ae33dc1 | trend_reversal_to_bull | 0.55 | gap up + buy climax, PM reversal up, but close below open |
| 35 | 85a3ea59533c | bull_trend_from_open | 0.55 | 3-hour "endless pullback" in the middle; late resumption to the high |
| 36 | e85595c17242 | trend_reversal_to_bear | 0.55 | pre-existing label, kept as-is |
| 40 | 8a3747cf23d0 | broad_bear_channel | 0.50 | bull morning → bear channel 10:45–12:45 → TR afternoon; could read `trading_range` |

### 4.4 Taxonomy gaps seen in this block

`triple_top` / `triple_bottom` (4 occurrences), "Ledge - magnet",
"Breakout mode", "Always In Long" — all recorded as `unmapped`, no new ids
proposed. Cumulative unmapped rate is unchanged in character from block 1.

## 5. Chart observations vs market data (inconsistencies)

- ADR-015 still governs: the charted instrument is ES futures, the broker CSV is
  the US500 CFD. Chart↔CSV bar-level identity remains `not_comparable`.
- Chart 38 (`68ee3cb24076`) prints "New ATH" and the price axis tops at ~7589,
  while charts of the same week show ~7540. The two captures may come from
  different contract months (SP500Z6 vs US500). Recorded as an observation, no
  data change.
- Chart 50 (`86c3b3034dac`) caption says "new all-time high (7,427.75)" while the
  axis reads 7,455 — the caption is inconsistent with the printed scale.
- Three charts of 2026-05-27 (39, 40, 41) all show the same session from
  different windows — useful as a cross-check set for the date decision in §4.1.

## 6. Evidence and file references

- Labels: `artifacts/labels/<image_id>.json` (18 new)
- Requests/responses: `artifacts/extraction_queue/<image_id>.{request,response}.json`
- Review pages: `artifacts/review/pages/index.html` (git-ignored)
- Review summary: `artifacts/review/review_summary.json` (git-ignored)
- Progress evidence: `docs/evidence/S5.md`
- Test brittleness fix: `tests/integration/test_date_align_pipeline.py` now asserts
  invariants (bucket partition = scanned labels; overrides = resolved count)
  instead of pinned 263/245 snapshots, which broke on every new labelling block.

Gate state at the time of writing: `python -m tasks check` → **GATE PASSED**
(ruff, format, mypy, pytest, coverage 87.67%, plan-compliance, public-safety).

## 7. What I need from you

1. **Review the 25 block-2 labels** (review pages above) and tell me which
   day_type / event calls you disagree with. Low-confidence ones are §4.3.
2. **Decide §4.1**: option (a) only, (a)+(b) with ADR-018, or (c) you give the
   correct dates.
3. **Approve (or correct) the 18 new labels for commit** so I can create the
   `S5: gold-test block 2 ...` commit and push.
4. Block 3 (charts 51–75) starts only after this checkpoint is closed.

## 8. Reviewer decisions (2026-12-19)

1. **Block-2 labels approved** - all 25 charts (18 new + 7 pre-existing) reviewed
   and accepted as written.
2. **The 4 low-confidence items approved** (`7dcc1ae33dc1`,
   `85a3ea59533c`, `e85595c17242`, `8a3747cf23d0`) - no changes requested.
3. **Date duplication (§4.1): option (a) chosen.** Non-trading manifest date
   candidates are dropped deterministically by the trading calendar; no ADR.
   Option (b) anchor matching (ADR-018) is NOT adopted now; option (c) manual
   list is NOT used. Implemented in `resolve_manifest_dates()` (see
   `docs/DECISIONS.md`, Decision 2026-12-19, and
   `tests/unit/test_manifest_dates.py`).
4. **Commit + push authorised** after updating README / HANDOFF / AGENTS and the
   status docs; then continue with block 3 (charts 51-75).
5. Still open after this review: the two CHECKPOINT D ambiguous labels
   (`74b07ffbe6c9`, `eb744a59b92e`) are the same weekend-filename defect and the
   manifest has a trading-day record for both (2026-03-20, 2024-11-11);
   left untouched pending an explicit CHECKPOINT D revision. The remaining
   two-valid-day ties across the frozen sample also remain open.
