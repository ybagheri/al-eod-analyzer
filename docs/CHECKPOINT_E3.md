# CHECKPOINT E #3 — Gold-Test block 3 (charts 51–75 of the frozen sample)

Date: 2026-12-19
Branch: `step/S5-gold-test`
Scope: the third 25 charts of the frozen Gold-Test sample
(`artifacts/sample_gold_test.json`, `frozen: true`, indices 51–75).
No label of this block has been committed yet; this document is the review
record that precedes the commit.

## 1. Charts processed and their IDs

| # | image_id | sample date | label date | day_type (label) | conf | events | origin |
|---|----------|-------------|------------|------------------|------|--------|--------|
| 51 | 4e96fb6e09ac | 2026-05-11 | 2026-05-08 | broad_bull_channel | 0.80 | 11 | pre-existing v2 |
| 52 | 2a6116048c82 | 2026-05-07 | 2026-05-07 | trading_range | 0.60 | 12 | new v3 |
| 53 | 2451e063322e | 2026-05-06 | 2026-05-06 | bull_trend_resumption | 0.70 | 8 | pre-existing v2 |
| 54 | 3bf8d1294aea | 2026-05-05 | 2026-05-04 | bull_trending_trading_range | 0.75 | 7 | pre-existing v2 |
| 55 | 11b8d24f5481 | 2026-05-04 | 2026-05-01 | broad_bear_channel | 0.65 | 12 | new v3 |
| 56 | f7b35d220c1d | 2026-05-04 | 2026-05-04 | trend_reversal_to_bear | 0.60 | 14 | new v3 |
| 57 | 55b594ea8064 | 2026-04-30 | 2026-04-30 | small_pullback_bull_trend | 0.60 | 10 | new v3 |
| 58 | 189730200a33 | 2026-04-29 | 2026-04-29 | trading_range | 0.70 | 9 | pre-existing v2 |
| 59 | 110e4e0eb532 | 2026-04-28 | 2026-04-28 | trading_range | 0.70 | 14 | new v3 |
| 60 | d941beadce26 | 2026-04-27 | 2026-04-24 | trading_range | 0.60 | 10 | new v3 |
| 61 | 429c4b00f762 | 2026-04-27 | 2026-04-27 | trading_range | 0.55 | 10 | new v3 |
| 62 | 68ca18b4045b | 2026-04-23 | 2026-04-23 | trading_range | 0.50 | 13 | new v3 |
| 63 | 85ca608069c4 | 2026-04-22 | 2026-04-21 | trading_range | 0.55 | 9 | new v3 |
| 64 | 1796f3637732 | 2026-04-21 | 2026-04-21 | broad_bear_channel | 0.80 | 8 | pre-existing v2 |
| 65 | b2bd8ba437ef | 2026-04-20 | 2026-04-17 | bull_trending_trading_range | 0.60 | 6 | pre-existing v2 |
| 66 | 627f681e97ef | 2026-04-20 | 2026-04-20 | trend_reversal_to_bull | 0.50 | 10 | new v3 |
| 67 | fa6c4d802532 | 2026-04-16 | 2026-04-16 | trading_range | 0.65 | 13 | new v3 |
| 68 | 53dd08148ef8 | 2026-04-15 | 2026-04-15 | bull_trend_from_open | 0.70 | 17 | new v3 |
| 69 | 4651b1536949 | 2026-04-14 | 2026-04-14 | bull_trend_from_open | 0.70 | 10 | new v3 |
| 70 | 6b8bc4e2c757 | 2026-04-13 | 2026-04-10 | trading_range | 0.55 | 17 | new v3 |
| 71 | cfab75fc3c09 | 2026-04-13 | 2026-04-13 | bull_trend_resumption | 0.55 | 13 | new v3 |
| 72 | a1665785d3aa | 2026-04-09 | 2026-04-09 | bull_trending_trading_range | 0.65 | 13 | new v3 |
| 73 | 15254ec5c819 | 2026-04-08 | 2026-04-08 | trading_range | 0.80 | 8 | pre-existing v2 |
| 74 | c4d388046286 | 2026-04-07 | 2026-04-07 | trading_range_bull_breakout | 0.55 | 14 | new v3 |
| 75 | 4d2d47856071 | 2026-04-06 | 2026-04-02 | trading_range | 0.65 | 7 | pre-existing v2 |

Labels written by this block: **17 new charts** (52, 55–57, 59–63, 66–72, 74).
Charts 51, 53, 54, 58, 64, 65, 73, 75 already had labels from earlier waves and
were **not** touched (8 charts). Block 3 is therefore 25/25 covered; the frozen
sample is **81/95** labeled overall.

The 8 pre-existing labels are older v2 labels
(`extraction_meta.prompt_version = extract_v2`, `model_id = muse-spark-opencode`):
`anchors = null`, time-anchored events (some with `bar_index_hint`), no
`n_bars_visible`, 64 events in total. They were not regenerated or extended.

## 2. Labeling decisions and corrections

- All 17 new labels were produced through the sanctioned path only:
  `brooks extract-batch gold-test` (prompt v3) → hand-written compact response →
  `brooks write-response` (strict validation, 0 rejections) →
  `brooks extract --fill-only` (deterministic conversion). No response or label
  file was hand-edited.
- All 17 new labels have `scope_ok = true`, `n_bars_visible = 78`, every event
  `bar_index_hint` / `end_bar_index_hint` inside `0..77`, taxonomy v1.3, prompt
  `extract_v3`, `needs_review = false` (labels and events). They hold 211 events
  in total, 58 of them `unmapped` with verbatim wording.
- Day-type disagreements with the frozen sample's `day_type` field were recorded
  as my own honest read, not copied. The sample's `day_type` is a stratification
  prior derived at sampling time, not ground truth. 22 of the 25 charts carry a
  prior (absent for 61, 62, 70); 14 agree and **8 differ**:

  | # | image_id | sample prior | label (mine) | why |
  |---|----------|--------------|--------------|-----|
  | 56 | f7b35d220c1d | trading_range | trend_reversal_to_bear | title "Opening Bear Reversal Selloff Then Trading Range"; failed breakout + wedge + bear major trend reversal + measured move down, then range |
  | 58 | 189730200a33 | broad_bear_channel | trading_range | pre-existing v2 label, kept untouched; title "Broad Bear Channel Inside Tradng Range Day" |
  | 63 | 85ca608069c4 | broad_bull_channel | trading_range | title "Gap Up Then Broad Bull Channel in Trading Range Day"; daily inset "Still Inside 4-day Broad Trading Range"; could read `broad_bull_channel` |
  | 65 | b2bd8ba437ef | trading_range | bull_trending_trading_range | pre-existing v2 label, kept untouched; title "Big Gap Up-Rally to New All-time High Then Trading Range" |
  | 66 | 627f681e97ef | broad_bull_channel | trend_reversal_to_bull | title "Opening Range Spike Down Then Tight Bull Channel"; tight bull channel bars 26–73 and end-of-day rally to open |
  | 71 | cfab75fc3c09 | bull_trend_from_open | bull_trend_resumption | title "Gap Down Opening Range Breakout into Bull Trend Day"; gap-down open, opening-range breakout (failed double top at Friday's high), then bull micro channels |
  | 72 | a1665785d3aa | trading_range | bull_trending_trading_range | title "Trending Trading Range Day with Upper and Lower Ranges"; opening range 0–27 then upper range |
  | 74 | c4d388046286 | trading_range | trading_range_bull_breakout | title "Gap Down to Wedge Trading Range Day with Late Breakout"; wedge/sell climax early, range most of the day, bull breakout bars 69–73 |

- Anchor/index convention: indices count from the first visible bar of the shown
  session on the true 0-based grid (first candle = 0, last = 77). The first three
  responses written for this block (52, 55, 56) were drafted on an earlier grid
  overlay whose first grid line was labelled 1, so their hints sit +1 bar vs the
  true 0-based index. They were kept as written (within the prompt's ±2 bar
  tolerance) rather than rewritten; the other 14 new labels were drafted on the
  corrected true-grid overlay. This is noted so the reviewer can check those
  three with the offset in mind.
- Insets (daily/HTF charts inside the screenshot) are recorded as one
  `unmapped` event with the verbatim inset caption, never as session events.
- Price-level markers ("Yesterday's high/low/close", RTH/ETH/Globex all-time
  highs incl. exact prices, "Big round number 7,000", "Overnight low") and
  advice/context notes are recorded as `unmapped` with verbatim wording. Day-part
  ranges use the `trading_range_begin` + `trading_range_end` pair. No new
  taxonomy ids were proposed; taxonomy stays v1.3.

## 3. Clean / quarantined counts

- `brooks extract --fill-only --allow-dirty --data-dir data/raw_batch1 --manifest
  artifacts/manifest_batch1.json --prompt-file config/prompts/extract_v3.md`:
  `scanned=270 labeled=192 skipped=78 pending=0 quarantined=0 valid_rate=0.81`
  (skipped = gold/reviewed labels kept).
- `artifacts/labels/`: 298 label files (281 before block 3 + 17 new).
- Block 3 quarantine count: **0**; all 17 new responses converted on the first
  pass.
- Side effect of `resolve_manifest_dates()` (option (a), commit `08ae2b6`): the
  `extract-batch` runs rewrote the `date:` line of 45 tracked
  `artifacts/extraction_queue/*.request.json` files (other blocks) to the
  canonical manifest date — 45 files, 1 line each, no other content changed.
  Those request files are carried in the block-3 commit.

## 4. Ambiguous / unresolved cases

### 4.1 Date differences vs the frozen sample

All 25 block-3 label dates equal the `status=ok` manifest record date. Eight
charts appear twice in the manifest (same image content under two valid
trading-day filename dates); the extractor keeps the first (`ok`) record's date.
Option (a) only drops non-trading-date candidates, so these two-valid-day ties
remain as-is and are reported here, never guessed:

| # | image_id | sample date | label date | manifest candidates | origin |
|---|----------|-------------|------------|---------------------|--------|
| 51 | 4e96fb6e09ac | 2026-05-11 | 2026-05-08 | 2026-05-08 (ok), 2026-05-11 (dup) | pre-existing v2 |
| 54 | 3bf8d1294aea | 2026-05-05 | 2026-05-04 | 2026-05-04 (ok), 2026-05-05 (dup) | pre-existing v2 |
| 55 | 11b8d24f5481 | 2026-05-04 | 2026-05-01 | 2026-05-01 (ok), 2026-05-04 (dup) | new v3 |
| 60 | d941beadce26 | 2026-04-27 | 2026-04-24 | 2026-04-24 (ok), 2026-04-27 (dup) | new v3 |
| 63 | 85ca608069c4 | 2026-04-22 | 2026-04-21 | 2026-04-21 (ok), 2026-04-22 (dup) | new v3 |
| 65 | b2bd8ba437ef | 2026-04-20 | 2026-04-17 | 2026-04-17 (ok), 2026-04-20 (dup) | pre-existing v2 |
| 70 | 6b8bc4e2c757 | 2026-04-13 | 2026-04-10 | 2026-04-10 (ok), 2026-04-13 (dup) | new v3 |
| 75 | 4d2d47856071 | 2026-04-06 | 2026-04-02 | 2026-04-02 (ok), 2026-04-06 (dup) | pre-existing v2 |

No date was overridden in this block. The two CHECKPOINT D ambiguous labels
(`74b07ffbe6c9`, `eb744a59b92e`) remain untouched.

### 4.2 Low-confidence day types (review focus)

| # | image_id | day_type | conf | why uncertain |
|---|----------|----------|------|----------------|
| 61 | 429c4b00f762 | trading_range | 0.55 | title "Lower and Upper Ranges up to New All-time High"; two tight ranges (bars 0–46, 48–74) then new RTH all-time high at bar 75; could read `trading_range_bull_breakout` |
| 62 | 68ca18b4045b | trading_range | 0.50 | title "Upper Range Bear Breakout 50% Pullback Then Sideways"; tight bull channel → tight range → bear breakout/MTR → selloff → 50% pullback → range into close; close below open; could read `trend_reversal_to_bear` or `bear_trending_trading_range` |
| 63 | 85ca608069c4 | trading_range | 0.55 | title "Gap Up Then Broad Bull Channel in Trading Range Day"; could read `broad_bull_channel` |
| 66 | 627f681e97ef | trend_reversal_to_bull | 0.50 | gap-down open, opening-range spike down, tight bull channel bars 26–73, end-of-day rally to open, close near open; could read `trading_range` |
| 70 | 6b8bc4e2c757 | trading_range | 0.55 | title "Gap Up Double Top Then Upper and Lower Trading Ranges"; upper range → tight bear channel bars 24–55 → lower range; close below open; could read `bear_trending_trading_range` |
| 71 | cfab75fc3c09 | bull_trend_resumption | 0.55 | gap-down open, opening-range breakout then bull micro channels and buy climax into close; could read `bull_trend_from_open` |
| 74 | c4d388046286 | trading_range_bull_breakout | 0.55 | gap down, wedge/sell climax early, range most of the day, bull breakout bars 69–73 near the close; could read `trading_range` |

### 4.3 Taxonomy gaps seen in this block

Of the 211 events in the 17 new labels, 58 are `unmapped` (verbatim wording
kept), grouped as:
- price-level / context markers: "Yesterday's high/low/close" variants,
  RTH/ETH/Globex all-time highs incl. exact prices ("New RTH all-time high
  (7,211.25)", "Prior All-time High (7,080.75)", …), "Big round number 7,000",
  "Overnight low", "Support at yesterday's high", "Buying pressure (buying back
  shorts)";
- daily-inset captions (e.g. "Daily inset - Trading Ranges Stepping Up",
  "Daily inset - Overnight Gap Up / Trending Trading Ranges");
- advice / session-context notes (e.g. "Close near open Doji day", "End of day
  profit taking", "Limit order market - Few swing setups throughout day …",
  "Many potential swing setups failed Difficult limit order trading throughout
  day", "Weak selling pressure All-time high magnet above").

No new taxonomy ids are proposed. Taxonomy remains v1.3.

## 5. Chart observations

- All 17 new charts are full-session EOD review charts (`scope_ok = true`); no
  scope-out image in this block.
- The 17 new labels all have `n_bars_visible = 78` and event/anchor indices in
  `0..77`. The 8 pre-existing v2 labels have `anchors = null` and no
  `n_bars_visible`; their own `bar_index_hint` values (37 hints total) are inside
  `0..77`.
- Eight manifest records are duplicated under two valid trading-day filenames
  (§4.1) — same defect class as CHECKPOINT E #2 §4.1, remainder unresolved.
- ADR-015 still governs chart↔CSV: charted ES futures vs broker US500 CFD is
  `not_comparable`; no market-data comparison was made in this block.

## 6. Evidence and file references

- Labels: `artifacts/labels/<image_id>.json` (17 new in block 3)
- Requests/responses: `artifacts/extraction_queue/<image_id>.{request,response}.json`
- Review pages: `artifacts/review/pages/index.html` (git-ignored; rebuilt
  2026-12-19, 298 chart pages)
- Review summary / report: `artifacts/review/review_summary.json`,
  `artifacts/review/extraction_report.json` (git-ignored)
- Progress evidence: `docs/evidence/S5.md`
- Temp working crops (not committed): local git-ignored true-grid overlays
  and zoom crops (path not recorded in the repo, public-safety rule)

Gate state at the time of writing: `python -m tasks check` → **GATE PASSED**
(ruff, format, mypy, pytest, coverage, plan-compliance, public-safety).

## 7. What I need from you

1. **Review the 25 block-3 labels** (17 new + 8 pre-existing; review pages
   `artifacts/review/pages/index.html`) and tell me which day_type / event calls
   you disagree with. Low-confidence ones are §4.2.
2. **Decide on the 8 date differences (§4.1)**: accept as-extracted, give
   overrides via the approved `--date-overrides` input (ADR-017 Option A), or
   approve a further date rule (needs ADR).
3. **Approve (or correct) the 17 new labels for commit** so I can create the
   `S5: gold-test block 3 ...` commit and push `step/S5-gold-test`.
4. `artifacts/sample_silver_dev.json` (Silver-Dev sample) starts only after this
   checkpoint is closed (next step of S5).

## 8. Reviewer decisions (2026-12-20)

1. **Block-3 labels approved** — all 25 charts (17 new + 8 pre-existing) reviewed
   and accepted as written; the 7 low-confidence day types (§4.2) approved.
2. **Date differences (§4.1) handled like CHECKPOINT E #2 (option a):** all 8
   two-valid-day ties keep the manifest `ok`-record date as extracted; no
   override applied, no new date rule / ADR. They remain recorded here, not
   reopened.
3. **Commit + push authorised** after updating HANDOFF / README / AGENTS and the
   status docs.
4. **Next:** stop working on the Gold-Test image_id list; build
   `artifacts/sample_silver_dev.json` (older covered blocks, newest-first) and
   continue toward concrete results.
