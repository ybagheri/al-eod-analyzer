# CHECKPOINT E #1 — Gold-Test block 1 (first 25 charts of the frozen sample)

> **Amendment notice (2026-11-11).** The human reviewer has reviewed this
> checkpoint. §4.2 (date findings), §5 (CFD vs futures) and §5.3 (the 15:55
> bar) are **superseded** by §8 below; the original text is kept unchanged as
> the audit trail. Read §8 first for the current decisions. The label content
> itself was **not** changed by the review.

Status: **awaiting user review**. Nothing in this checkpoint has been committed
(commit/push/merge require explicit approval).

- Plan of record: `docs/PLAN_V2.md` §S5 item 3 ("USER CHECKPOINT E at the end of
  each 25-chart Gold-Test block, in the style 'ok = whole page approved, inline
  note = that item only'").
- Frozen sample: `artifacts/sample_gold_test.json` (95 charts, newest block
  2026-03-05..2026-07-22, SHA-256 `0dd7b2d4108c1a5e0a4426e50224d0d3ec055eaee1f41df76a8cd26fbd181bd7`).
- Block 1 = the **first 25 sample charts in sample order** (dates 2026-06-16 ..
  2026-07-22). All 25 have labels; all 25 need your review.
- Review pages: `artifacts/review/pages/index.html` (per-chart pages
  `artifacts/review/pages/<image_id>.html`, image left / label right, low
  confidence first). Rebuild with:
  `brooks review-queue --manifest artifacts/manifest_batch1.json --data-dir data/raw_batch1`.

## 1. Charts processed and their IDs

| # | image_id | session date (file) | day_type | conf | events | unmapped | label source |
|---|----------|---------------------|----------|------|--------|----------|--------------|
| 0 | d540bad0caab | 2026-07-22 | trading_range | 0.65 | 4 | 0 | fresh (prev. session) |
| 1 | 96b38d89d57d | 2026-07-21 | bull_trend_from_open | 0.60 | 11 | 3 | fresh (revised here) |
| 2 | 7a1ee789632b | 2026-07-20 | spike_and_channel_bear | 0.80 | 10 | 3 | fresh (revised here) |
| 3 | 911e8e79967b | 2026-07-17 | trading_range | 0.60 | 4 | 0 | fresh (prev. session) |
| 4 | 8a30f46fe52d | 2026-07-16 | broad_bear_channel | 0.80 | 7 | 0 | fresh (prev. session) |
| 5 | ac7c1de5de36 | 2026-07-15 | broad_bear_channel | 0.50 | 9 | 0 | fresh (prev. session) |
| 6 | 544b2e0f24ab | 2026-07-14 | trading_range | 0.60 | 15 | 2 | fresh (new here) |
| 7 | 1a14e1e8dd2a | 2026-07-13 | bear_trend_from_open | 0.85 | 14 | 5 | fresh (new here) |
| 8 | 46a4b17701fd | 2026-07-13 | trading_range_bull_breakout | 0.70 | 6 | 0 | **pre-existing** (R-FINISH) |
| 9 | a6af34fc5bef | 2026-07-09 | small_pullback_bull_trend | 0.55 | 15 | 5 | fresh (new here) |
| 10 | 578bb173359e | 2026-07-08 | spike_and_channel_bear | 0.55 | 18 | 1 | fresh (new here) |
| 11 | 024bb28c12d8 | 2026-07-07 | bear_trend_from_open | 0.75 | 8 | 0 | **pre-existing** (R-FINISH) |
| 12 | 181fcdcbaae8 | 2026-07-06 (see §4.2) | spike_and_channel_bear | 0.70 | 12 | 5 | fresh (new here) |
| 13 | ebec39f5d3e0 | 2026-07-06 | bull_trend_from_open | 0.70 | 20 | 4 | fresh (new here) |
| 14 | e875236d683d | 2026-07-01 | trend_reversal_to_bear | 0.70 | 19 | 7 | fresh (new here) |
| 15 | 34f32520a737 | 2026-06-30 | bull_trend_from_open | 0.80 | 15 | 3 | fresh (new here) |
| 16 | 07c8c16ebfa4 | 2026-06-29 (see §4.2) | trading_range | 0.70 | 17 | 5 | fresh (new here) |
| 17 | a028ea1b14d9 | 2026-06-29 | small_pullback_bull_trend | 0.55 | 15 | 6 | fresh (new here) |
| 18 | a88d9bebe37c | 2026-06-25 | bear_trending_trading_range | 0.70 | 8 | 0 | **pre-existing** (R-FINISH) |
| 19 | d353443e6252 | 2026-06-24 | bull_trending_trading_range | 0.45 | 18 | 5 | fresh (new here) |
| 20 | d9dbffbf4721 | 2026-06-23 | trading_range | 0.75 | 15 | 5 | fresh (new here) |
| 21 | a911ffb00764 | 2026-06-22 | trading_range | 0.55 | 17 | 5 | fresh (new here) |
| 22 | fa898e2e9764 | 2026-06-22 | trading_range | 0.65 | 9 | 0 | **pre-existing** (R-FINISH) |
| 23 | 1a0475c1435c | 2026-06-17 | trading_range_bear_breakout | 0.60 | 15 | 3 | fresh (new here) |
| 24 | 970c36614898 | 2026-06-16 | bear_trending_trading_range | 0.55 | 21 | 7 | fresh (new here) |

"fresh" = labelled in this/previous session from the chart image via the compact
v3 file-exchange (`brooks write-response`). "pre-existing" = R-FINISH-era label
from the batch-1 waves (2026-10), converted to labels on 2026-11-10; they were
**not** re-read or edited by me — they need your review too.

## 2. Labeling decisions and corrections

Corrections applied to the four drafts left by the previous session (each was
re-checked against the actual image before being pushed to the queue):

- `7a1ee789632b` (2026-07-20): high-of-day hint 12 → **2** (the day high is the
  opening gap-up spike, not midday); low-of-day hint 78 → **72**; spike end hint
  added (11); added Lower High, second "Wedge Bear Flag" (~54), "MM Bear Spike
  Breakout" as `measured_move`, and the two Double Bottoms (~48, ~74).
- `96b38d89d57d` (2026-07-21): `day_close_vs_open` near → **above** (close
  7544.5 is above the bar-1 open); low-of-day hint 78 → **5** (the morning low at
  the OIOO zone); added Micro-Double Top, Parabolic/Opening/HR-Opening wedges,
  the "20+ bar Trading Range" note, the afternoon Double Top.
- `544b2e0f24ab` (2026-07-14) and `1a14e1e8dd2a` (2026-07-13): labelled from
  scratch (15 and 14 events).

Decision rules applied (per `config/prompts/extract_v3.md`):
- on-chart blue title outranks the filename title;
- compound wording (e.g. "Double Top Bear Flag at EMA", "2nd Leg Bear Trap")
  → `kind: "unmapped"` + verbatim `raw_label`; bare wedge/flag/double-top words
  use their canonical ids;
- traps → `failed_breakout` with direction = the trap's result;
- `mm` → `measured_move`; day-part ranges emitted as `trading_range_begin` +
  `trading_range_end` pairs;
- bar indices taken from the structure the note points at, not from where the
  text sits (e.g. "Tight Bear Channel Vacuum Test … High 1 Buy" → h1 at bar 12,
  not at the text position);
- "h3" has no taxonomy id → `unmapped` with the verbatim wording
  (charts 16, 19, 24).

## 3. Clean / quarantined counts

- Queue: **263 request/response pairs, 0 request-only, 0 pending**.
- Labels: **263 files** (235 unique image_ids inside `manifest_batch1`), **0 quarantined**
  (`artifacts/labels_failed/` empty).
- Last convert run: `brooks extract --provider file --data-dir data\raw_batch1
  --manifest artifacts\manifest_batch1.json --prompt-file config/prompts/extract_v3.md
  --limit 400 --fill-only --allow-dirty` → scanned=289, labeled=241, skipped=48
  (reviewed-history guard), pending=0, **quarantined=0**, valid_rate=1.00.
- Every new response passed `brooks write-response` strict validation (0
  rejections after the four drafts above were corrected).

## 4. Ambiguous / unresolved cases

**4.1 Low-confidence day types (need your call).**

| chart | chosen | confidence | alternative |
|-------|--------|-----------|-------------|
| 9 a6af34fc5bef | small_pullback_bull_trend | 0.55 | bull_trend_from_open (chart also says "Bull Trend from the Open") |
| 10 578bb173359e | spike_and_channel_bear | 0.55 | trend_reversal_to_bull (afternoon bull reversal + endless pullback) |
| 12 181fcdcbaae8 | spike_and_channel_bear | 0.70 | — (date question, §4.2) |
| 17 a028ea1b14d9 | small_pullback_bull_trend | 0.55 | trend_reversal_to_bull (climactic bear reversal at the open) |
| 19 d353443e6252 | bull_trending_trading_range | 0.45 | bear_trending_trading_range (title "Trending Trading Range Day" is undirected; net close above open but the mid-session leg was bear) |
| 21 a911ffb00764 | trading_range | 0.55 | bear_trending_trading_range (bear spike & channel leg) |
| 24 970c36614898 | bear_trending_trading_range | 0.55 | trading_range |

**4.2 Filename/date mismatches (flagged, NOT changed).** Two block-1 charts show a
different session than their filename says:

- `181fcdcbaae8` — file `..._2026_07_06.jpg`, but the axis day markers read
  **Thu → Fri** and the shape matches the broker's **Thursday 2026-07-02** session
  (morning rally high, 13:55 low, close below open). Monday 2026-07-06 was a flat
  morning that closed up (that is the other 07-06 file, `ebec39f5d3e0`, which
  matches correctly).
- `07c8c16ebfa4` — file `..._2026_06_29.jpg`, but the axis markers read
  **Fri → Mon** and the chart's own note says "Last Friday of Quarter 2"; its
  shape matches the broker's **Friday 2026-06-26** session (gap down, 11:40
  high, 09:30 low, close above open).

Both labels describe the chart as seen; the stored date still comes from the
manifest/filename. If you agree, the fix is a date override in the S4
`date_overrides` mechanism (or a note that these two stay out of Gold-Test).

**4.3 Other unresolved items.**
- `10401c705b30` — the only open human-review item in the gold registry
  (gold yes/no), due at this checkpoint per S5 item 4.
- 93 `unmapped` raw-label rows exist across the batch-1 labels (taxonomy-gap
  report: `artifacts/review/review_summary.json`). The block-1 charts contribute
  74 unmapped rows; most are compound wording or chart-level levels/advice
  ("Yesterday's Close", "Failed H3", "2R Opening Range", "Big Round Number
  $7500 magnet", "6 possible reactions to FOMC announcement").
- Two equal-level near-ties in the anchors (both flagged, no silent choice):
  - `ebec39f5d3e0` (2026-07-06): two candidate day highs (≈13:00 and ≈15:15-15:20,
    both ≈7598-7600). Recorded HOD = **70**; broker data also puts the high at
    15:20.
  - `d353443e6252` (2026-06-24): equal lows at ≈13:30 and ≈15:00-15:30 (same
    level). Recorded LOD = **74** (broker data puts the low at 15:40).

## 5. Chart observations vs market data (inconsistencies)

**5.1 Basis gap (expected, not an error).** The charts are E-mini S&P 500
futures; the only market series available is the broker's `US500` CFD
(`data/market/raw/rates_US500_M5.csv`). Measured basis (chart − CFD) on the
reviewed sessions: 2026-06-16 ≈ +55, 2026-06-17 ≈ +53, 2026-06-22 ≈ +50,
2026-06-24 ≈ +50, 2026-06-29 ≈ +45..+50, 2026-07-08 ≈ +41, 2026-07-09 ≈ +36.
It is **not constant within a session**, so anchors are always recorded from the
chart and market data is used only as a shape cross-check.

**5.2 First-hour direction disagreements (CFD "up" vs chart "down").**
- 2026-07-13 (`1a14e1e8dd2a`): CFD bar-12 close > bar-1 open ("up"), chart
  shows the gap-down + drop to 7531 and a close of the first hour below the
  open ("down").
- 2026-07-09 (`a6af34fc5bef`): same pattern — CFD "up", chart "down".
- Likely cause (not yet proven): the CFD's first RTH bar is a wide-range opening
  print (2026-07-09 bar 1: O 7507.8 / L 7491.3 — an 18-point bar with the low
  at the open), i.e. a rollover artefact rather than a clean ES 9:30 bar. The
  label keeps the **chart** reading; the disagreement is recorded, not resolved.

**5.3 US500 CFD session-tail glitch (data-quality issue for S3/S4).** On several
sessions the CFD's **15:55 ET bar** carries the daily rollover / evening-session
print instead of an RTH bar, which corrupts the session close and sometimes the
high/low:
- 2026-06-26 bar 78: O 7377.6 / L **7322.6** / C 7324.3 right after a 7377 close
  (a −55 point glitch bar);
- 2026-06-29 bar 78: H **7460.1** — the day's high appears in the rollover bar;
- 2026-06-24: the ES closing print appears in bar 79 (16:00) rather than 15:55.
Recommendation (needs your approval, not applied): exclude the 15:55 ET bar and
read the session close from the 16:00 bar in the S3/S4 market-data tooling.

**5.4 Where chart and market data agreed (spot-check).** HOD/LOD bar indices
matched within ±1 bar on 2026-06-16, 2026-06-17, 2026-06-22, 2026-06-23,
2026-06-26, 2026-06-29, 2026-07-08; the 2026-06-24 and 2026-07-06 sessions had
the near-ties described in §4.3. First-hour direction and close-vs-open agreed
on all of those except the two sessions in §5.2.

## 6. Evidence and file references

- `docs/evidence/S5.md` — running S5 log (sessions 2026-11-05, 2026-11-10).
- `docs/STATUS.yaml` — counts, `s5_progress`, notes (updated 2026-11-10).
- `docs/DECISIONS.md` — "Gold-Test sample selection and freeze" (2026-11-05).
- `artifacts/sample_gold_test.json`, `artifacts/gold_test_manifest.json`
  (frozen), `artifacts/samples/gold-test.json` (index view).
- `artifacts/gold_test_responses/<image_id>.json` — the v3 payloads I authored.
- `artifacts/extraction_queue/<image_id>.{request,response}.json` — 263 pairs.
- `artifacts/labels/<image_id>.json` — 263 labels.
- `artifacts/review/pages/index.html` — review pages for your pass.
- `scripts/` tools used: `brooks extract-batch gold-test`, `brooks write-response`,
  `brooks extract --fill-only`, `brooks review-queue`.

## 7. What I need from you

1. Review the 25 block-1 charts in `artifacts/review/pages/index.html`
   (ok = whole page approved, inline note = that item only).
2. Decision on `10401c705b30` (gold yes/no).
3. Ruling on the two filename/date mismatches (§4.2) and on the low-confidence
   day types (§4.1).
4. Approval (or not) for the market-data tail-bar fix in §5.3, and whether the
   CFD first-hour artefact (§5.2) should be excluded from anchor validation.
5. Approval to commit this work (branch `step/S5-gold-test`, currently
   uncommitted) and whether to continue with block 2 (charts 26-50) afterwards.

---

# 8. Reviewer decisions (2026-11-11)

Recorded by the human reviewer on 2026-11-11. These decisions supersede §4.2,
§5 and §5.3 where they conflict; the earlier observations stay above as the
audit trail. Decisions are also recorded in `docs/DECISIONS.md`
(ADR-015, ADR-016, "Gold-Test block 1 reviewer decisions").

## 8.1 Chart `181fcdcbaae8` — filename date CONFIRMED CORRECT

- Filename date `2026-07-06` is **correct** (reviewer decision).
- No change to the date, the file name, the manifest entry or the label
  metadata. The label stands exactly as read from the chart.
- The agent's 2026-11-10 hypothesis (that the chart showed the Thu 2026-07-02
  session, based on the axis day markers) is **not adopted**. It remains in §4.2
  as an observation with no action. Note for the audit trail: the same reviewer's
  methodology clarification (§8.3) means the CFD shape comparison that
  supported that hypothesis is `not_comparable`, i.e. the hypothesis was never
  established in the first place.

## 8.2 Chart `07c8c16ebfa4` — human-confirmed date discrepancy (override candidate)

- The chart shows the session **2026-06-26**; the filename/manifest say
  **2026-06-29**. This is a **human-confirmed discrepancy**.
- **Not applied yet.** The file is not renamed, the frozen Gold-Test sample and
  `artifacts/gold_test_manifest.json` are not modified, and the label is not
  modified.
- Recorded as a human-confirmed **date-override candidate** in
  `artifacts/date_decisions.json` under the new top-level key
  `date_override_candidates` (a decision record only; the current code does not
  read it, so nothing in the pipeline changes).
- The safe procedure and the implementation options are in §8.4.

## 8.3 CFD vs futures — the broker CSV is not the charted instrument

- The human reviewer confirms: the MetaTrader-exported CSV represents a
  **Dow Jones CFD**, **not** the futures contract depicted in the Brooks chart
  images (E-mini S&P 500). Recorded as **ADR-015**.
- Therefore:
  - chart-derived labels are **authoritative**; no label may be rejected or
    modified because it disagrees with the CSV;
  - every chart↔CSV comparison (absolute price, OHLC, highs/lows, session
    close, candle shape, intraday moves) is marked **`not_comparable`**;
  - the CSV is **contextual / secondary evidence only**;
  - `not_comparable` is a documentation/evidence status, **not** a taxonomy id:
    no new taxonomy entry is introduced and the existing label schema
    (`scope_ok` / `scope_note`) and attachment statuses
    (`attached` / `candidate` / `unresolved`) are unchanged.
- Consequence for earlier steps: the S3 similarity gate (ADR-014) compared
  ES-chart anchors against US500 bars, so its evidence and the derived
  `eval.tolerance_bars = 5` are cross-instrument and are recorded as
  `not_comparable`. The tolerance stays in `config/default.yaml` as a
  provisional assumption and must be re-derived against the actual ES series
  (`SP500Z6` export) before S7 treats it as validated. This is now an open
  risk for S7.
- Consequence for the S5 labels: **none** — all 25 block-1 labels stand as
  read from the chart images. The §5 observations (basis gap of +36…+55
  points, first-hour disagreements, HOD/LOD near-ties) are retained as
  observations but carry no corrective action and are not evidence of a
  labelling error.

## 8.4 MetaTrader timestamp semantics and the 15:55 anomaly

- The human reviewer confirms: MetaTrader CSV timestamps are **candle OPEN
  times**. A bar stamped `15:55` covers 15:55-16:00; a bar stamped `16:00` is
  the next interval. Recorded as **ADR-016**.
- Consequences:
  - the ET RTH session 09:30-16:00 consists of the bars stamped
    `09:30 … 15:55` (78 bars); the `16:00` bar is outside RTH. This matches
    `SessionCalendar.session_bars()` exactly (bar_index 0 = 09:30 = interval
    start; last RTH bar stamped 15:55) and is consistent with the broker-time
    rule `server = ET + 7 h`;
  - the `15:55` bar is **not** dropped, and the `16:00` close is **not**
    substituted for it. The agent's earlier suggestion (§5.3) is **withdrawn**;
  - the outlier prints stay an **unresolved data-quality finding**: over the
    whole export the ET 15:55 bar's |close-open| has a median of 2.5 points
    and a p95 of 10.2 points, and only **2 of ~1,619 sessions** exceed 20
    points (2024-12-18: −41.6; 2026-06-26: −53.3), plus one isolated wick on
    2025-03-07 (+8.2 above its neighbours). Cause unknown (broker print /
    feed event); no correction, rewrite or exclusion is applied and the raw
    CSV is untouched.

### 8.4.1 Defect found while inspecting S3/S4 (reported, not fixed)

`LabelAttacher._bars_for_et_date` (`src/brooks_lab/application/label_attachment.py`)
selects **every** bar whose ET date equals the session date — 276 bars for the
near-24h CFD series — instead of the 78-bar RTH window, and
`_bar_ref_for_index` then maps calendar bar indices (0-based from the 09:30
open) straight onto that list. Probe on 2026-07-16:

```
bars for ET 2026-07-16: 276
bars[0]   -> ET 2026-07-16 00:00     (should be 09:30)
bars[114] -> ET 2026-07-16 09:30     (the RTH open bar)
bars[191] -> ET 2026-07-16 15:55     (the last RTH bar)
bars[-1]  -> ET 2026-07-16 23:55
calendar bar_count for 2026-07-16: 78
```

Impact: every `BarRef` in `artifacts/label_attachment.json` carries a constant
**+114-bar** offset (its OHLC/timestamps belong to the wrong bar), and the
range check `0 <= bar_index_hint < len(bars)` is too permissive (275 instead of
78). The attached/candidate/unresolved **counts** are unaffected (they do not
depend on the offset). Not fixed in this task (no code change without approval);
it is an open risk for S4/S7 and must be resolved before any attachment-derived
metric is trusted.

## 8.5 Exact safe procedure to apply the `07c8c16ebfa4` override (NOT executed)

Current state of the mechanism (inspected 2026-11-11):

| Piece | File | Behaviour today |
|---|---|---|
| Date normalisation | `src/brooks_lab/application/date_alignment.py` (`DateAligner.align_one`) | derives `normalized` **from the label's own `date` field**; no override input |
| Override artefact | `DateAligner.write_overrides` → `artifacts/date_overrides.json` | **output only** (image_id → normalized date, regenerated on every run) |
| Checkpoint-D ledger | `artifacts/date_decisions.json` + `DateAligner.write_review` → `artifacts/date_review.json` | records decisions for **ambiguous/missing** items only (e.g. `non_attachable`); the decision string is free-form but is only surfaced for ambiguous/missing labels |
| Attachment | `scripts/attach_labels.py` | consumes **only** `artifacts/date_inventory.json`; it does not read `date_overrides.json` or `date_decisions.json` |

Consequence: **no existing supported workflow can attach this chart to
2026-06-26** without either changing the label's `date` field or extending the
S4.1 aligner. Three options, all requiring an ADR + user approval:

- **Option A - aligner override input (recommended, no label mutation).**
  Add an optional `--date-overrides` input to `scripts/date_align.py` and a
  `date_override` branch in `DateAligner.align_one` that (a) replaces
  `normalized` with the human-confirmed date, (b) records a
  `NormalizationStep(step="human_override", detail="<image_id>: <from> -> <to>")`
  in the provenance, and (c) keeps `original` untouched. Then re-run
  `scripts/date_align.py` and `scripts/attach_labels.py`. The label file, the
  manifest and the frozen Gold-Test files stay byte-identical. Requires: ADR,
  new tests, and a re-run of the S4.1/S4.3 artefacts (both are regenerated
  artifacts, not frozen ones).
- **Option B - human-sourced label date correction.** Apply a correction
  through the existing human review path (`brooks review-apply`) that sets the
  label's `date` to 2026-06-26 with `source: "human"` and a history entry.
  This mutates a label file, therefore it conflicts with the current freeze
  rules for Gold-Test labels ("a test fails if any frozen label changes
  without an ADR") and would need an explicit ADR + user approval.
- **Option C - exclude from attachment.** Record the case as `non_attachable`
  in the Checkpoint-D ledger (the mechanism that already exists for the two
  Sunday-dated charts). The chart stays in the Gold-Test label set but is not
  attached to bars, so it cannot contribute bar-derived metrics. Safest
  immediately, but it discards a usable session.

Recommended order: A (with C as the interim state if the user wants the
attachment run to stay clean until A is implemented).

## 8.6 Still open after the review

1. **`10401c705b30` gold yes/no** — unchanged, still awaiting the reviewer's
   explicit decision (not made by the agent).
2. **The seven low-confidence day types** (§4.1) — not resolved by guesswork;
   they still need a human call or a recorded "leave as is".
3. **74 unmapped raw-label rows** in block 1 (compound wording, chart levels,
   advice notes; "h3" has no taxonomy id) — unchanged, no taxonomy change made.
4. **S4.3 attachment +114-bar offset** (§8.4.1) — new, needs approval to fix.
5. **`eval.tolerance_bars = 5` is cross-instrument** (§8.3) — needs
   re-derivation against the real ES series before S7 treats it as validated.
6. **Commit of the block-1 work** — still not committed; awaiting approval.
   Block 2 (charts 26-50) has **not** been started.
