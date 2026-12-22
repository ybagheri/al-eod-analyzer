
## ADR-012 - Master re-plan v2.6: tiered labels, market-data-first, validator-gated writes (2026-10-19, accepted)

- Context: the 2026-10-19 wave finished R-FINISH (extraction_queue 244/244
  filled, 0 pending, 162 batch-1 labels, 0 quarantines, pytest 166 green),
  but the roadmap to Phases 6-12 was unworkable: the old plan implied
  vision-labeling all 1678 unique charts by file exchange (~800+ agent
  turns; P1), market data (Phase 5b) was not started while being the
  critical path (P2), axis/time ambiguity was unresolved (P3), dataset
  size was never tied to statistical need (P12/P13), and several process
  failures (hand-written JSON, BOM, copy-slip, stale-prompt overwrite)
  kept recurring (P5). The user supplied a master re-plan prompt (v2.6,
  now saved verbatim as `docs/PLAN_V2.md`, SHA-256 in
  `docs/PLAN_V2.sha256`). This ADR records the adoption and the decisions
  that follow from it. `docs/MASTER_PROMPT.md` remains the reference for
  architecture/principles but is superseded by `docs/PLAN_V2.md` for
  phase order, dataset sizing and process.
- Decision (summary; normative text is PLAN_V2 itself):
  1. Images are ground truth for EVALUATION, not the product; the product
     is a deterministic engine on real M5 bars. Phase 5b (market data)
     jumps ahead of further extraction.
  2. Scope is data-driven and newest-first: coverage C comes from the
     broker feed (`US500` CFD and/or stitched futures contracts), N_cov
     decides Case A/B/C sizing (ADR-012 sizing table in PLAN_V2 آ§3), and
     the chronological split freezes the newest block as Gold-Test
     (`splits.test_start_date`; boundary never moves).
  3. Tiered labels: Bronze (title-map day_type + bronze sanity), Silver-Dev
     (vision, compact schema v3), Gold-Test (human-reviewed, frozen,
     newest block), Hard set (active learning, dev only). Label-only pool
     outside coverage. R-FINISH: in-progress work is finished (now
     complete); R-NEW: every NEW chart sent to vision must be inside
     coverage, newest block first. Charts used to design the
     taxonomy/prompt (the 33 originals + 38 calibration charts) are
     contaminated by image_id AND session date; contaminated dates never
     enter Gold-Test.
  4. Extraction v3: compact schema with `anchors` (bar-index hints),
     validator-gated `brooks write-response` (atomic, BOM-less, strict),
     dirty-tree guard, migration table `config/taxonomy_migrations.yaml`
     with quality: exact|lossy so future enum changes never invalidate
     stored labels; taxonomy v1.3 is frozen for bulk labeling (P6).
  5. Public-safety policy (P9): the repo stays PUBLIC (user decision;
     old checkpoint A retired). `scripts/public_safety_scan.py` scans the
     working tree and full git history; images, `data/`, market data,
     `config/local.yaml`, secrets, personal paths and >1 MB blobs must
     never be tracked; a flagged item is a USER CHECKPOINT.
  6. Process (P5, P8): `docs/STATUS.yaml` is the single source of status
     (synced to README/ROADMAP/HANDOFF by `scripts/sync_status.py` with a
     failing test); `scripts/backup.py` zips `artifacts/` before bulk
     steps; `python -m tasks check` gains a plan-compliance check
     (STATUS schema, one in_progress step, evidence files, Gold-Test
     frozen hash, public-safety, human-label history, `S<k>:` commit
     format); git hooks (`.githooks/`, `core.hooksPath`) and CI
     (`.github/workflows/gate.yml`) enforce the same gate; steps run on
     `step/S<k>-<name>` branches, merged to main only after user
     approval, tagged `S<k>-done`.
- Consequences: ROADMAP.md is rewritten to the S0..S13 table with the
  statuses at adoption (Phases 0-4 done; S0 just starting; S1..S13
  pending); no further chart labeling under the old workflow (R-NEW
  governs everything); similarity gate (S3) decides evaluation tolerance
  (GO-FINE / GO-STRUCTURAL / STOP); docs stale text is fixed in S0; any
  deviation from PLAN_V2 requires an ADR and explicit user approval.

## ADR-013 - Legacy-id migration decisions (R-FINISH 8b, 2026-10-20, accepted)

- Context: after the R-FINISH conversion pass (243/244 queue responses
  mapped, 0 quarantines), stored labels still carried legacy taxonomy ids
  (bull_channel, trending_trading_range, reversal_day,
  small_pullback_bull/bear_trend_from_open as day types; low_2_top,
  wedge_bull_channel, triple_top, parabolic_wedge, spike_and_channel and
  day-type ids used as events inside `events`). A first migration table
  demoted these to `other`/`null` + bare needs_review, which loses
  attributes. The user ruled on every mapping (decisions verbatim below).
  Taxonomy stays v1.3: no new event ids, no version bump; only a
  day-type enum re-admission (`bull_channel`), a day-level modifier list,
  a session-open-provenance field and an enumerated
  `needs_review_reason` are added (schema-additive, see the ADR).
- Decisions:
  1. `bull_channel` (day type) is NOT renamed by id. Mapping is decided by
     the on-chart qualifier in the title/note text: "tight"/"small
     pullback" -> `small_pullback_bull_trend`; "broad" ->
     `broad_bull_channel`; bare "channel" -> `bull_channel` stays canonical
     with width=unspecified. `bull_trending_trading_range` is a separate
     day-type symbol still; do not merge it with `broad_bull_channel`.
  2. Dropping "from_open" from an id is allowed ONLY if the information is
     kept: new field `starts_at_session_open` (true/false/unknown) plus
     `starts_at_session_open_source` (title|note|marker|none). Evidence
     must come from the title/note wording or a session-start marker
     (dotted vertical line / date label) directly before the first bar of
     the move; the id itself is NOT evidence and the first visible bar is
     NOT the session open (prior-session bars may be visible). Without
     image evidence: unknown + needs_review (reason missing_evidence).
  3. Compound legacy ids map structurally, never blindly to null:
     `low_2_top` -> `l2` + modifier `at_top` (+ expectation recorded);
     `wedge_bull_channel` -> event `channel` + modifier `with_wedges`
     (width qualifier stays a modifier; none -> width unspecified);
     `triple_top` -> `double_top` + touches=3 (alternative reading
     `range_resistance` kept in review); `parabolic_wedge` -> `wedge` +
     modifier `parabolic` + `at_top`/`at_bottom` implied by direction
     (title first, then dotted-line slope; undecided -> needs_review
     reason ambiguous_direction); `spike_and_channel` -> split into two
     phase rows (`spike` + `channel`, linked, direction from the move)
     when the title evidences it, else needs_review (missing_evidence).
     Remaining unmappable legacy ids go to the S5 review pass as
     `label: null` + `raw_label` + an enumerated
     `needs_review_reason` (never a bare null).
- Conditions common to every lossy rule (hard guarantees):
  - `raw_label` is always kept verbatim.
  - Every migrated row records `mapped_from` (old id) and `rule_id`
    (rule name in `config/taxonomy_migrations.yaml`) and emits a log line.
  - No rule may change `direction` or `outcome` of a row (verified by
    charts-own-image tests).
  - Each rule has a test against the stored label of the chart(s) it came
    from (tests/integration/test_migration_rules.py).
  - The dry run (12 charts, migration replay on stored labels, run on a
    branch/copy after checkpoint commit + backup) reports: rows per
    chart, remapped count by rule_id, needs_review count by reason,
    attributes lost (must be 0) and any row whose direction or outcome
    changed (must be empty).
- Consequences: `config/taxonomy_migrations.yaml` gains handler-backed
  rules (`taxonomy_migrations` + rule_id); loader emits `mapped_from`,
  `rule_id` and `needs_review_reason`; `scripts/migration_dryrun.py`
  produces `artifacts/migration_dryrun.json` on request.


## ADR-014 - Broker time rule + similarity gate outcome (S3, Phase 5b, 2026-11-01, accepted)

- Context: US500 M5 CSV exported from MT5 lives in data/market/raw/rates_US500_M5.csv
  (2020-07-22 16:00 -> 2026-10-23 23:50, 394,817 rows, 1,619 server days). Phase 5b
  needs the server->exchange-time offset to (a) align RTH sessions for coverage
  counting and (b) run the similarity gate that sets the evaluation tolerance.
- Empirical derivation (scripts/empirical_broker_offset.py): the 5-min bar with the
  highest tick volume on each day aligns with 09:30 ET under server = ET + 7 h
  (best fixed offset -7.0 h; both DST and non-DST regimes agree; 23.8% exact,
  27.0% within 5 min, median error 10 min across 1,619 days). Equivalently the
  broker server clock follows US DST: UTC+2 in standard time, UTC+3 in daylight.
  Stored in config/broker_time.yaml (symbol_rules.US500 and SP500Z6).
- Decision: adopt server = ET + 7 h (US DST) as the broker time rule. coverage-probe
  uses DST-aware offsets (-2 h standard / -3 h daylight, since it treats server
  timestamps as UTC before converting to ET). n_cov = 1,209 complete RTH sessions
  (US500, DST-aware).
- Similarity gate (scripts/similarity_gate.py): run on 9 labels with bar-index
  anchors, 7 valid against real bars. Direction agreement 85.7% (6/7), median
  |bar-index error| 0 bars. Gate decision: GO-STRUCTURAL (agreement 75-90%,
  median error <= 3). Consequence: eval.tolerance_bars = 5 in config/default.yaml;
  evaluation uses tolerance آ±5 bars and "present within window" logic only.
  Not STOP -> no USER CHECKPOINT C triggered.

## Decision - Gold-Test sample selection and freeze (S5, 2026-11-05)

- Context: S5 item 1 requires a deterministic, seeded sample file `artifacts/sample_gold_test.json` built from covered charts only, newest block first, stratified by day-type family, frozen before any Gold-Test labeling or model tuning. Case A applies (N_cov = 1,209 >= 400): Gold-Test = newest ~100 charts (min 80).
- Selection method: newest_date_block. All 1,678 unique batch-1 charts were joined with title_map_batch1.json; covered = resolved date inside [2020-07-22, 2026-10-23] (US500 DST-aware coverage, n_cov=1,209). Covered charts were grouped by calendar date (all files of a date share the same split), dates sorted newest-first, and whole dates accumulated newest-first until the count reached the target zone (>= 80 min, ~100 target). The newest block spans 2026-03-05 .. 2026-07-22 across 80 dates.
- Result: 95 charts (>= 80 min, within target zone), stratified by day_type family. Family breakdown: trading_range 33, trend_from_open 20, broad_channel 15, unmapped/other 9, spike_and_channel 6, small_pullback_trend 6, trend_resumption 2, trending_trading_range 2, tr_breakout 1, trend_reversal 1.
- Exclusions: 307 charts outside coverage, 1 chart without a date, 1 undated newly-observed chart (not part of batch-1, not included). No existing S2 labels were modified or silently reused as Gold-Test annotations.
- Freeze: `artifacts/sample_gold_test.json` has `frozen: true`; `artifacts/gold_test_manifest.json` has `frozen: true` with the 95 image_ids. The sample's SHA-256 is recorded below. Any change to a frozen Gold-Test label requires an ADR + user approval; Gold-Test is read-only for engine/tuning.
- SHA-256 of `artifacts/sample_gold_test.json` (canonical, pre-sha content): 0dd7b2d4108c1a5e0a4426e50224d0d3ec055eaee1f41df76a8cd26fbd181bd7.
- SHA-256 of `artifacts/gold_test_manifest.json`: 88cab4f09d901ca7e02de13407d31c2f02ceba828aab38deb27944478e6921ee.

## ADR-015 - Instrument mismatch: broker CSV is not the charted futures contract (2026-11-11, user-approved)

- Context: the MT5 export metadata confirms (2026-11-11) that the
  MetaTrader-exported CSV represents **US500 / Standard & Poor's 500 CFD**
  (path `Indices\Indices CFD 2\US500`, see `data/market/raw/US500_export_info.txt`),
  while the Al Brooks chart images depict E-mini S&P 500 (ES) futures.
  These are **different instruments** and must not be treated as
  interchangeable ground truth. Absolute price levels, OHLC, session
  highs/lows/close, candle shape and intraday moves therefore differ between
  the two sources for reasons that are not labelling errors.
- Decision:
  1. **Chart-derived labels are authoritative.** A chart label is never
     rejected, corrected or re-rated because it disagrees with the broker CSV.
  2. Every comparison between a chart-derived value (anchor, price read, bar
     index, candle shape) and the broker CSV is marked **`not_comparable`**.
     `not_comparable` is a documentation/evidence status, not a label id and
     not a taxonomy entry: no new taxonomy id is introduced, and the label
     schema (`scope_ok` / `scope_note`) and the attachment statuses
     (`attached` / `candidate` / `unresolved`) are unchanged.
  3. The broker CSV remains **contextual / secondary evidence only**.
  4. Consequence for earlier steps: the S3 similarity gate (ADR-014) compared
     ES-chart anchors against US500 bars, so its evidence - and the
     `eval.tolerance_bars = 5` derived from it - are cross-instrument and are
     therefore recorded as **`not_comparable`**. `tolerance_bars = 5` stays in
     `config/default.yaml` as a provisional assumption and must be re-derived
     against the actual ES series (`SP500Z6` export, ADR-014) before it is
     treated as validated. Tracked as an open risk for S7 (see
     `docs/evidence/S5.md` and `docs/STATUS.yaml`).
  5. Chart-internal evidence (axis day markers, on-chart date references,
     annotator notes) remains the primary source for session-date questions.
- Impact on S5 labelling: none - all block-1 labels stand as read from the
  chart image. The earlier "CFD vs chart" observations are retained in
  `docs/CHECKPOINT_E1.md` as an audit trail and re-labelled `not_comparable`.

## ADR-016 - MetaTrader CSV timestamps are candle OPEN times (2026-11-11, user-approved)

- Context: the human reviewer confirms (2026-11-11) that MetaTrader CSV
  timestamps denote the **open** of the candle, not its close.
- Decision:
  1. `time_server` is the **open** time of the bar. For M5: a bar stamped
     `15:55` covers 15:55-16:00; a bar stamped `16:00` is the next interval.
  2. The US RTH session 09:30-16:00 ET therefore consists of the bars stamped
     `09:30 ... 15:55` (78 bars for a regular day); the bar stamped `16:00` is
     outside RTH. This matches `SessionCalendar.session_bars()` (bar_index 0 =
     09:30 = interval start, last RTH bar stamped 15:55) and is consistent with
     the broker-time rule `server = ET + 7 h` (ADR-014).
  3. The `15:55` bar must **not** be dropped, and the `16:00` bar's close must
     **not** be substituted for it. The earlier suggestion to do so (raised by
     the agent in `docs/CHECKPOINT_E1.md` 2026-11-10) is **withdrawn**.
  4. Outlier prints observed on the ET 15:55 bar (2024-12-18 and 2026-06-26,
     |close-open| > 40 points against a 2.5-point median and 10.2-point p95
     over the whole history; one isolated wick on 2025-03-07) remain an
     **unresolved data-quality finding**. Cause unknown (broker print / feed
     event); no correction, rewrite, exclusion or "fix" is applied, and the
     raw CSV stays untouched.
- Open defect reported (not fixed in this task, code changes need approval):
  `LabelAttacher._bars_for_et_date` selects **all** bars whose ET date equals
  the session date (276 bars for the near-24h CFD series) instead of the
  78-bar RTH window, and `_bar_ref_for_index` then maps calendar bar indices
  (0-based from the 09:30 open) directly onto that list. Measured on
  2026-07-16: the 09:30 ET bar sits at position **114**, so every BarRef in
  `artifacts/label_attachment.json` carries a constant +114-bar offset and the
  range check `0 <= bar_index_hint < len(bars)` is too permissive (275 instead
  of 78). Counts of attached/candidate/unresolved are unaffected (they do not
  depend on the offset), but the referenced OHLC/timestamps are wrong.

## Decision - Gold-Test block 1 reviewer decisions (S5, 2026-11-11, user-approved)

- Context: CHECKPOINT E #1 (`docs/CHECKPOINT_E1.md`) was reviewed by the human
  reviewer on 2026-11-11. Two filename/date cases were decided.
- Decision 1 - `181fcdcbaae8`: the **filename date 2026-07-06 is correct**.
  No change to the date, filename, manifest entry or label metadata. The
  agent's 2026-11-10 hypothesis (that the chart showed the Thu 2026-07-02
  session) is **not adopted**; the observation stays in the audit trail but
  carries no action.
- Decision 2 - `07c8c16ebfa4`: the chart shows the session **2026-06-26** while
  the filename/manifest say 2026-06-29. This is a **human-confirmed date
  discrepancy**. The file is not renamed, the frozen Gold-Test sample/manifest
  are not touched, and the label is not modified. The case is recorded as a
  human-confirmed **date-override candidate** in
  `artifacts/date_decisions.json` (new top-level key
  `date_override_candidates`, inert for the current code) and in
  `docs/CHECKPOINT_E1.md` آ§8.
- Not applied: the S4.1 workflow has no supported override input today
  (`scripts/date_align.py` derives the normalized date from the label's own
  `date`; `DateAligner.write_overrides` is an output artifact; and
  `scripts/attach_labels.py` consumes only `artifacts/date_inventory.json`).
  The exact safe procedure and the three implementation options are documented
  in `docs/CHECKPOINT_E1.md` آ§8.4 and require an ADR + user approval before
  any of them is executed.

## ADR-017 - RTH-window fix in LabelAttacher + Option A date-override input (2026-12-15, user-approved)

- Context: ADR-016 recorded an open defect found during the block-1 inspection
  (`docs/CHECKPOINT_E1.md` 8.4.1): `LabelAttacher._bars_for_et_date` selected
  every bar whose ET date equals the session date (276 bars for the near-24h
  CFD series) instead of the 78-bar RTH window, so every `BarRef` in
  `artifacts/label_attachment.json` carried a constant +114-bar offset (probe
  on 2026-07-16: the 09:30 ET bar sat at index 114) and the `bar_index_hint`
  range check was too permissive (275 instead of 78). Separately, the reviewer
  confirmed the `07c8c16ebfa4` date discrepancy but the S4.1 workflow had no
  supported override input (`docs/CHECKPOINT_E1.md` 8.5, Option A).
- Decision (implemented in the working tree by the previous session, verified
  and documented here on 2026-12-15):
  1. `_bars_for_et_date` now selects only session bars: same ET date AND ET
     time in [`session_open_et`, `session_close_et`); closed days return an
     empty list. `SessionCalendar` remains the single source for session
     bounds (ADR-014/ADR-016, 78 bars for a regular day).
  2. The `bar_index_hint` range check uses
     `calendar.bar_count(session_date)` instead of `len(bars)`, so a hint
     outside [0, 78) can no longer be silently mapped.
  3. Option A override input: `scripts/date_align.py` accepts
     `--date-overrides <json>` (flat `{image_id: ISO date}` or
     `{"overrides": {...}}`); `DateAlignerConfig.date_overrides` is consulted
     in `DateAligner.align_one`; a human override is recorded as
     `NormalizationStep(step="human_override", ...)` and the label's own
     `original` date is preserved. Invalid ISO, out-of-coverage and closed-day
     overrides return the documented classifications instead of guessing.
     Label files, the frozen Gold-Test sample/manifest and the raw CSVs are
     never mutated.
  4. `artifacts/date_overrides_input.json` holds the reviewer-confirmed
     `181fcdcbaae8 -> 2026-07-06` (a no-op: the label already carries that
     date; it exercises the mechanism end to end). The `07c8c16ebfa4`
     candidate (2026-06-26) stays recorded as a candidate and is NOT applied.
  5. Artifacts regenerated 2026-12-15 with the fixed code:
     `artifacts/date_inventory.json` 263 labels / 245 resolved (0 date changes
     vs the previous run; the +19 records are labels created since),
     `artifacts/label_attachment.json` (git-ignored) 245 eligible / 105
     attached / 109 candidate / 31 unresolved; every probed `BarRef` now
     carries `bar_index_et` 0..77 with `timestamp_et` between 09:30 and 15:55
     and `bar_count_available = 78`. The pre-fix run was computed over 226
     eligible labels (107/90/29), so the counts are not directly comparable;
     the stricter range check is expected to move some hints out of range.
  6. Tests: new regression tests in `tests/unit/test_label_attachment.py`
     (RTH window filter, BarRef correctness at indices 0/1/77, closed day,
     hint range) and `tests/unit/test_date_alignment.py` (override applied /
     invalid / out-of-coverage / closed-day, original preserved).
- Status: **ACCEPTED (user-approved 2026-12-15).** The code fix and the
  regenerated artifacts are the approved state; the decision is recorded in
  `docs/STATUS.yaml` and `HANDOFF.md`.
- Open risk: attachment-derived metrics (and `eval.tolerance_bars = 5`, still
  cross-instrument per ADR-015) must be recomputed after approval before S7
  treats them as validated.


## Decision 2026-12-19 - duplicate manifest dates resolved by the trading calendar (option (a) of CHECKPOINT E #2 §4.1, user-approved)

- Context: `artifacts/manifest_batch1.json` lists the **same image content** (same
  `image_id`) under two different filename dates for 26 of the 95 frozen
  Gold-Test charts. `ExtractionService.run` walked records sorted by filename, so
  the alphabetically-first record's date won; `BatchService.candidates` used the
  last record instead - the prompt date and the label date could disagree.
- User decision (2026-12-19): **option (a)** - a deterministic filter, treated
  as a bug fix, not an ADR. `resolve_manifest_dates()` in
  `src/brooks_lab/application/extraction.py` now collapses duplicate dates per
  `image_id`: candidates that are not trading sessions (`SessionCalendar`) are
  dropped, so a weekend/holiday filename can never become the label date.
  Remaining ties (both candidates are sessions) keep record order and are
  reported as `ambiguous manifest dates` warnings; anchor-based disambiguation
  (option (b), ADR-018 candidate) is **not** implemented; option (c) manual
  override list is **not** used.
- Both `run()` and `candidates()` use the canonical date; duplicate records for
  the same `image_id` are processed once (`scanned` counts unique ids).
- Tests: `tests/unit/test_manifest_dates.py` (single date unchanged, weekend
  candidate dropped, tie reported + first kept, missing date stays None, prompt
  and label use the canonical date).
- Effect on existing labels: none of the 281 committed/working-tree labels is
  rewritten by this change. 28 manifest duplicates with a non-trading candidate
  are dropped, including `7b897fb9eae8` (2026-06-07 Sunday -> 2026-06-05) whose
  label already carries the valid date.
- Two CHECKPOINT D "ambiguous" labels (`74b07ffbe6c9` 2026-03-22, `eb744a59b92e`
  2024-11-10) are the same weekend-filename defect; the manifest carries a
  trading-day record for both (2026-03-20 and 2024-11-11). They are **left
  untouched** until the user explicitly confirms closing the CHECKPOINT D
  non_attachable decision; the rule is recorded here so it is not lost.
- Still open (unchanged): the remaining ties (two valid trading days) need
  ADR-018 anchor matching or a manual list before gold dates can be trusted for
  the 16 mismatching charts.

## Decision 2026-12-20 - CHECKPOINT E #3 reviewer decisions (S5, user-approved)

- Context: CHECKPOINT E #3 (`docs/CHECKPOINT_E3.md`) covered the third 25
  Gold-Test charts (sample indices 51-75): 17 new v3 labels + 8 pre-existing v2
  labels, 25/25 covered, frozen sample 81/95 labeled.
- Decision 1: block-3 labels approved as written; the 7 low-confidence day types
  (charts 61, 62, 63, 66, 70, 71, 74) approved.
- Decision 2: the 8 two-valid-day date ties in block 3 (charts 51, 54, 55, 60,
  63, 65, 70, 75) are handled **like CHECKPOINT E #2 (option a)**: the manifest
  `ok`-record date stays as extracted, no override is applied, no new date rule
  or ADR is introduced. The ties stay recorded in `docs/CHECKPOINT_E3.md` §4.1
  and are not reopened.
- Decision 3: after commit + push, stop iterating on the Gold-Test `image_id`
  list; the next step is `artifacts/sample_silver_dev.json` (older covered
  blocks, newest-first).

## Decision 2026-12-20 - S4.3 bronze sanity + S5.1 Silver-Dev sample (S5)

- Context: S4.3 bronze sanity report was deferred to S5 (open risk in
  `docs/evidence/S4.md`); S5.1 requires deterministic seeded sample files from
  covered charts only, excluding `scope_ok=false` and unresolved
  bronze-flagged charts. `splits.test_start_date` was still missing from
  `config/default.yaml` (plan §3 requires it once the test block is frozen).
- `splits.test_start_date: "2026-03-05"` recorded in `config/default.yaml`.
  It equals the frozen Gold-Test sample `date_range.start`; the boundary never
  moves (older data joins dev only).
- S4.3 bronze sanity implemented in
  `src/brooks_lab/application/bronze_sanity.py` + `scripts/bronze_sanity.py`;
  thresholds in `config/default.yaml` under `bronze.*`:
  `atr_period=14`, `first_hour_bars=12`, `range_to_atr_high=2.0`,
  `range_to_atr_low=0.5`, `min_trend_fraction=0.45`,
  `max_pullback_depth=0.75`. Metrics per RTH session from real US500 CFD M5
  bars: open-to-close direction, first-hour direction, session range vs prior
  14-complete-session ATR, bull/bear bar fraction (trend-ness), and
  adverse running-extreme pullback depth / session range.
- Bronze flags (all `review_status: "unresolved"`, `comparison_status:
  "not_comparable"` per ADR-015 - contextual sanity notes only, never label
  corrections): `session_incomplete`, `close_direction_mismatch`,
  `first_hour_direction_mismatch`, `range_too_large_vs_atr`,
  `range_too_small_vs_atr`, `low_trend_fraction`, `deep_pullback`.
  Report `artifacts/bronze_sanity.json`: 1370 covered dated charts, 1054
  complete / 316 incomplete sessions, 611 flagged (316 data quality, 295
  contradictions), 759 unflagged. `mismatch_rates_by_day_type` carries the
  detection pass plus `clean_statistics_excluding_unresolved_flags` (only
  unflagged complete sessions enter bronze statistics until reviewed, plan
  S4.3).
- S5.1 sample implemented in `src/brooks_lab/application/silver_sample.py` +
  `scripts/build_silver_sample.py`. Scope: covered canonical dates in
  `[2020-07-22, 2026-10-23]` strictly before `splits.test_start_date`
  (1275 older charts after excluding the 95 frozen Gold-Test ids). Exclusions:
  582 unresolved bronze flags, 3 existing-label date conflicts
  (`06908b946c78`, `1f04748b215d`, `eb744a59b92e`), 2 existing-label
  `needs_review=true` (`c56472557dcd`, `ebd6728cac60`), 1 gold-date-group
  alias (`2c2f1bbb00b8`: its canonical date 2026-03-04 is also the canonical
  date of Gold-Test chart `c687a6d8722f`, whose sample item date is
  2026-03-05 - date groups never cross the split). Eligible pool: 687.
- Selection (seed `20261220`, target 300): day-type family from title-map
  `day_type` mapped to the same 10 families as Gold-Test; quotas proportional
  to eligible older covered population with existing valid labels locked as a
  floor (Hamilton largest remainder, family-name tie-break); remaining slots
  filled by ascending `SHA-256(f"{seed}|{image_id}")`; items ordered
  newest-first and grouped in 21 three-calendar-month blocks B01..B21
  anchored at the test boundary. Result: 300 charts = 106 existing labels +
  194 new, dates 2026-03-03 .. 2021-02-01. Artifacts
  `artifacts/sample_silver_dev.json` and CLI index
  `artifacts/samples/silver-dev.json` (BatchService reports 194 pending new
  charts in block order).
- SHA-256 method (same canonical method as Gold-Test): SHA-256 of UTF-8 bytes
  of `json.dumps(payload_without_sha256, indent=2, sort_keys=True,
  ensure_ascii=False) + "\n"`. Silver-Dev sample SHA-256:
  `677fb840ce2a1a0f29510ff8c2e30fac997d0bc22f6b99ee6288eaf2570e5573`.
- Sample membership is fixed by the built file; do not rebuild it while
  labeling (the `existing_label` annotations reflect the 2026-12-20 build
  state). Existing labels remain untouched; no label was re-extracted or
  edited.
- Rules: `AGENTS.md` adds R-SAMPLE; `docs/evidence/S5.md` records commands,
  metrics and open risks. Tests: `tests/unit/test_bronze_sanity.py` (8 tests)
  and `tests/unit/test_silver_sample.py` (9 tests).

## Decision 2026-12-21 - Silver-Dev labeling batch, date ties, pivot to S6 (user-approved)

- Context: the last four request-only queue items (`20bb4b24c46f`,
  `ea6ea1a91f91`, `0f994438f6a1`, `eb944e1e20fe`) were completed alongside
  four earlier B01 Silver-Dev labels (`a428c5af45e0`, `394315b6efcc`,
  `e570d7e4e201`, `f646d3efe661`), bringing the queue to 306/306 pairs and
  306 labels (0 pending, 0 quarantined). All eight charts belong to the fixed
  Silver-Dev sample (114/300 labeled; 186 new charts pending).
- Date ties: two new two-valid-day ties appeared in the manifest:
  `ea6ea1a91f91` (`2025-11-26` `ok` record vs `2025-12-01` duplicate) and
  `394315b6efcc` (`2026-01-02` `ok` record vs `2026-01-05` duplicate). Per the
  user's instruction they are handled like earlier ties (R-DATE option (a) and
  block 2/3 handling): keep the manifest `ok`-record date as extracted, report
  the duplicate, no override, no new date rule/ADR.
- User directive: after updating `HANDOFF.md`, `README.md` and `AGENTS.md`
  and committing/pushing this batch, stop working through the Silver-Dev
  `image_id` list and do not queue additional charts automatically. Move to
  forward tangible work; S6 (Python streaming engine v0 / `PATTERN_SPEC.md`)
  is parallel with S5 in PLAN_V2 and is next. Silver-Dev labeling remains
  paused/partially complete (S5 in_progress, 114/300) and can resume only on
  explicit user request.
- Consequences: R-DATE 2026-12-21 and R-PIVOT recorded in `AGENTS.md`; S5
  stays in_progress in `docs/STATUS.yaml`; Gold-Test untouched and frozen;
  eight new Silver-Dev labels remain pending the plan's human review steps.

## Decision 2026-12-21 - S6 engine v0 (PATTERN_SPEC + deterministic streaming engine)

- Scope: PLAN_V2 S6 core set only: `trading_range_begin/end`, `spike`/`channel`
  phases, `wedge`, `double_top`/`double_bottom`, `major_trend_reversal`,
  `failed_breakout`, `measured_move`, `trend_line_break`,
  `major_bull_surprise`/`major_bear_surprise`, `h1`/`h2`/`l1`/`l2`, plus
  rule-based day-type classification at provisional checkpoints (bars 6/12/24/36)
  and final EOD. No new taxonomy ids: all emitted ids exist in taxonomy v1.3;
  broad/tight channel wording maps to existing day types
  (`broad_bull_channel`/`broad_bear_channel`, `small_pullback_*_trend`) plus the
  generic `channel` event. The remaining v1.3 ids stay out of scope for v0 and
  are listed in `docs/PATTERN_SPEC.md` §8.
- Engine architecture: pure stdlib modules under `src/brooks_lab/engine/`
  (`bar`, `config`, `indicators`, `swings`, `lifecycle`, `daytype`, `patterns`,
  `engine`, `golden`, `util`); YAML loading isolated in
  `infrastructure/engine_config.py`. All tunables live under `engine.*` in
  `config/default.yaml` (including `atr_floor`, `stall_range_max_atr`,
  `surprise_invalidate_retrace_pct`); only 0/1 normalization bounds and a
  documented 0.5 neutral ratio are numeric literals.
- Lifecycle: every label opens `PROVISIONAL` with stable id `<kind>-<sequence>`,
  then moves to `CONFIRMED` or `INVALIDATED` (rule or timeout) with
  `first_seen_bar`, `confirmed_bar`, `invalidated_bar`, `end_bar`, `score`,
  `flip_count`, and numeric `detail`. Deterministic per-bar output order is
  documented in `docs/PATTERN_SPEC.md` §1.
- Day-type scores are heuristic, normalized rule scores (not calibrated
  probabilities); evaluation/calibration is S7. No tuning on Gold-Test; Gold-Test
  remains frozen and untouched.
- Golden vectors: `tests/golden/engine_v0.json` holds 13 synthetic bar scenarios
  with exact serialized outputs; `scripts/generate_golden_vectors.py [--check]`
  regenerates/verifies. No-look-ahead is tested exhaustively on every prefix of
  every golden vector plus a hypothesis random-walk property test.
- Consequences: S6 marked done in `docs/STATUS.yaml` (evidence `docs/evidence/S6.md`);
  S5 remains `in_progress`/paused at 114/300 Silver-Dev labels (parallel clause in
  PLAN_V2, no charts queued); next forward step is S7. `docs/PATTERN_SPEC.md` is
  the source for the later MQL5 port (S10).

## Decision 2026-12-22 - S7 evaluation framework and first baseline

- Split definition: `dev` = resolved covered labels dated strictly before
  `splits.test_start_date` (`2026-03-05`), excluding every frozen Gold-Test
  sample id; `test` = the frozen Gold-Test sample ids only
  (`artifacts/sample_gold_test.json`, 95 ids). Gold-Test charts keep their
  frozen sample dates (one chart resolves to 2026-03-04), so the test date range
  starts 2026-03-04. Incomplete sessions and unresolved dates are excluded and
  counted in `load.excluded`.
- Test-run guard: `brooks evaluate --split test` checks
  `artifacts/eval_runs.jsonl` before loading any Gold-Test label or bar and
  refuses a second test run for the same `ENGINE_VERSION`. Every run logs
  timestamp, engine version, engine config hash, taxonomy version, artifact
  path and summary. `S6-engine-v0` consumed its single test run on
  2026-12-22T07:17:41+00:00.
- Metrics and CIs: day-type accuracy with Wilson CI and macro-F1 (over classes
  present in truth) with day-block bootstrap CI at checkpoints bar_12/24/36/eod;
  event one-to-one matching by kind within +/-1/3/5 bars on CONFIRMED engine
  labels with overall/per-kind P/R/F1, direction agreement, detection latency,
  provisional->confirmed rate, label flip rate and false positives/day; small
  samples (n < 15) flagged insufficient. Baselines: majority (for test taken
  from the dev artifact, never from test labels), title-prior (contextual per
  ADR-015 with the stated bronze noise ceiling), and oracle-kind-and-direction
  random-timing with fixed seed; lifts reported.
- Tuning: `brooks tune` is dev-only (no `--split` option), date-blocked CV
  (`eval.tune_folds=3`), logs all trials to `artifacts/tune_trials.jsonl` and
  writes an advisory `artifacts/tune_best.json`; it never edits
  `config/default.yaml` and never reads the test split. `eval.tune_max_trials`
  matches the 10 grid entries; the best advisory trial
  (`breakout_buffer_atr: 0.05`) is not applied.
- Result: first honest baseline for `S6-engine-v0` is far below all baselines:
  dev (n=176) EOD accuracy 0.142 [0.098, 0.201], macro-F1 0.046, event F1 0.039
  [0.032, 0.046] vs random-timing F1 0.207; test (n=80) EOD accuracy 0.138
  [0.079, 0.230], macro-F1 0.061, event F1 0.069 [0.056, 0.081] vs random
  0.205. No profitability claims; numbers with CIs are in
  `docs/EVAL_REPORT.md`, `artifacts/eval_dev.json`, `artifacts/eval_test.json`.
- Consequences: S7 marked done in `docs/STATUS.yaml` (evidence
  `docs/evidence/S7.md`); S5 remains `in_progress`/paused; next forward step is
  S8 (active-learning Hard set + engine iteration) on dev only, with Gold-Test
  reserved for tagged candidate versions.
