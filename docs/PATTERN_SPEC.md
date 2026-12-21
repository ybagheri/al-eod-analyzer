# PATTERN_SPEC — Streaming engine v0 (S6)

Status: S6 v0 specification, aligned with `src/brooks_lab/engine/` and
`config/default.yaml` (`engine.*`). Taxonomy: **v1.3** (frozen; no new ids).

This document defines the numeric, bar-based behaviour of the pure-Python
streaming engine. It is the reference for the MQL5 port (S10) and for the
evaluation harness (S7). It deliberately covers the **core set** first; the
remaining taxonomy v1.3 event ids are listed as out of scope in §8.

## 1. Conventions

- **Bar index**: 0-based from the session open (0..77 for a regular 78-bar
  session). All rules are evaluated on a **closed bar**; no rule reads a future
  bar. `Bar` has `open/high/low/close/tick_volume`; `span = high - low`;
  `body = |close - open|`; `body_ratio = body / span` (0 when `span == 0`).
- **Session length**: `engine.session_bars` (default 78) unless the caller
  supplies a runtime `session_length` (e.g. a half-day or synthetic golden
  vector). The engine never resets mid-session.
- **Thresholds**: every tunable value is named under `engine.*` in
  `config/default.yaml` and loaded into immutable `EngineConfig`. Numeric
  literals 0/1 are normalization bounds and 0.5 is an explicitly documented
  neutral ratio (used when a range is zero); they are not tunables.
- **Output order per bar** (deterministic; golden vectors depend on it):
  1. resolve pending provisional labels in creation order (confirm/invalidate);
  2. update swings (a pivot may be confirmed with `swing_confirm_bars` lag);
  3. detect `spike` / `channel`;
  4. detect `trading_range_begin` / `trading_range_end`;
  5. detect `failed_breakout` candidates/failures;
  6. detect `major_bull_surprise` / `major_bear_surprise`;
  7. if a swing was confirmed: `h1/h2/l1/l2`, `wedge`, `double_top`/`double_bottom`,
     `major_trend_reversal`, measured-move setup;
  8. detect `trend_line_break` on every bar;
  9. check an active measured-move setup for target-zone touch;
  10. emit a day-type forecast if the bar is a checkpoint or EOD.
- **Determinism**: no clock, randomness, I/O or floating-point dependence on
  iteration order of sets/maps. Ties in day-type scoring resolve by the fixed
  `DAY_TYPES` order.

## 2. Indicators and swing detection

### 2.1 EMA and EMA slope

`ema_period` (20). Standard EMA seeded with the SMA of the first `ema_period`
closes: `ema = SMA` on bar `ema_period-1`, then
`ema_t = ema_{t-1} + 2/(ema_period+1) * (close_t - ema_{t-1})`.

`ema_slope_atr = (ema_t - ema_{t-trend_slope_bars}) / atr_eff` when both EMA
values exist; otherwise `0.0`. Regime:

- bull regime: `ema_slope_atr > ema_flat_slope_atr`;
- bear regime: `ema_slope_atr < -ema_flat_slope_atr`;
- flat regime: otherwise.

### 2.2 ATR

`atr_period` (14). True range of bar `t` is
`max(span_t, |high_t - close_{t-1}|, |low_t - close_{t-1}|)` (first bar:
`span`). Wilder ATR: seed with the SMA of the first `atr_period` true ranges,
then `atr_t = (atr_{t-1} * (atr_period-1) + tr_t) / atr_period`.

Before the ATR warmup completes, `atr_eff` uses the **cumulative mean true range
of all bars seen so far** (same data, no look-ahead), then
`atr_eff = max(value, atr_floor)` (`atr_floor` = 0.0001) so divisions are safe.
After warmup `atr_eff = max(atr, atr_floor)`.

### 2.3 Swings

`swing_confirm_bars` (2). A pivot high at bar `p` is confirmed at bar
`t = p + k` when `p - k >= 0`, `high[p] >= high[i]` for all `i` in
`[p-k, p-1]`, and `high[p] > high[i]` for all `i` in `[p+1, p+k]`. Pivot low is
the mirror with lows (`<=` left, `<` right). The engine stores the pivot bar's
`high` and `low` with the swing; `price` is the pivot extreme. Swings are
confirmed strictly at `p + k`, never earlier.

## 3. Label lifecycle

Every pattern label is created as `PROVISIONAL` on its **first seen bar** with a
stable id `<kind>-<sequence>` (sequence per kind per session). Fields:
`start_bar` (pattern start, may be before the first seen bar), `first_seen_bar`,
`confirmed_bar` (null until confirmed), `invalidated_bar` (null unless
invalidated), `end_bar` (confirmation/invalidation bar, null while provisional),
`score` (v0 binary rules emit `1.0`; reserved for later calibration),
`flip_count` (incremented if a provisional label's direction is revised), and
`detail` (numeric levels plus `invalidation_reason` on invalidation).

- `PROVISIONAL -> CONFIRMED` when the confirmation rule fires on a later bar
  (never on the first seen bar).
- `PROVISIONAL -> INVALIDATED` when the invalidation rule fires or when
  `bar_index >= first_seen_bar + pattern_timeout_bars` (reason `timeout`).
- Terminal states never change. Confirmation/invalidation is reported as a
  separate `LabelUpdate` with the same `label_id`.
- `direction` values: `bull`, `bear`, `neutral`. For `failed_breakout` the
  direction is the **failed breakout side** (upside breakout fails -> `bull`,
  downside breakout fails -> `bear`); for `wedge` it is the expected resolution
  side (rising wedge -> `bear`, falling wedge -> `bull`).

## 4. Core event definitions

All `pattern_timeout_bars` defaults are 12; "timeout" means invalidation at
`first_seen_bar + pattern_timeout_bars` if neither confirm nor invalidate fired.

### 4.1 `trading_range_begin` / `trading_range_end`

Config: `range_lookback_bars` (12), `range_overlap_pct` (60), `range_max_atr`
(4.0), `ema_flat_slope_atr` (0.5), `breakout_buffer_atr` (0.1),
`range_cooldown_bars` (3).

**Range metrics** on bar `t` (needs at least `range_lookback_bars` bars): window
= last `range_lookback_bars` bars; `high`/`low` = window extremes;
`span_atr = (high-low)/atr_eff`; `overlap_ok` = percentage of adjacent pairs in
the window whose high/low ranges touch or overlap is `>= range_overlap_pct`;
`flat` = `|ema_slope_atr| <= ema_flat_slope_atr`.

- `trading_range_begin` (direction `neutral`): provisional when there is no
  active range, no pending range label, cooldown elapsed, and
  `span_atr <= range_max_atr` and `flat` and `overlap_ok`. `start_bar` = first
  bar of the window. Detail freezes window `high`/`low`. Earliest provisional:
  bar `range_lookback_bars - 1`.
  - Confirm: next bar still satisfies all range conditions and its close is
    inside the frozen `[low, high]`.
  - Invalidate: close outside the frozen `[low, high]`, metrics unavailable, or
    timeout. On invalidation, range-begin cooldown starts.
  - On confirmation the range becomes active with frozen `high`/`low`.
- `trading_range_end` (direction `bull`/`bear`): while a range is active,
  provisional when close `> high + breakout_buffer_atr * atr_eff` (bull) or
  close `< low - breakout_buffer_atr * atr_eff` (bear). `start_bar` = range
  start; detail freezes `high`/`low`.
  - Confirm: next bar close remains beyond the boundary (`> high` for bull,
    `< low` for bear). The active range ends; `range_cooldown_bars` starts; the
    breakout direction becomes day-type context.
  - Invalidate: next bar close returns inside/equal (`<= high` / `>= low`);
    the range stays active. (This also covers the failed-breakout case; a
    separate `failed_breakout` label may be emitted by §4.5.)

### 4.2 `spike` / `channel` (spike-and-channel phases)

Config: `spike_min_bars` (3), `strong_body_ratio` (0.6), `spike_range_mult`
(1.5), `trunc_push_pct` (50.0), `channel_min_bars` (5),
`channel_min_overlap_pct` (50.0), `channel_pullback_max_bars` (2),
`channel_cooldown_bars` (5).

- **Strong bar**: `span > 0` and `body_ratio >= strong_body_ratio`; direction is
  bull if `close > open`, bear if `close < open`.
- `spike`: consecutive strong bars in the same direction form a run. Provisional
  on the bar where run length reaches `spike_min_bars` if the run's **average
  span** `>= spike_range_mult * atr_eff`. `start_bar` = first bar of the run;
  detail: run `high`, `low`, last `close`, `average_range_atr`. Direction = run
  direction. Earliest provisional: bar `spike_min_bars - 1`.
  - Confirm: next bar close continues beyond the spike's last close (`> close`
    for bull, `< close` for bear). On confirmation the spike context flag is set
    and the channel phase starts.
  - Invalidate: next close retraces more than `trunc_push_pct` of the spike
    range from its extreme (bull: `close < high - (high-low)*pct/100`; bear:
    `close > low + (high-low)*pct/100`), or timeout.
- `channel`: starts only after a `spike` is **confirmed**. Starting with the
  spike-confirmation bar, for each bar compare its range with the previous bar:
  if overlap percentage of the smaller range is `>= channel_min_overlap_pct` the
  overlap counter increments and misses reset; otherwise misses increment and a
  run of misses `> channel_pullback_max_bars` resets the counter. Provisional
  when the counter reaches `channel_min_bars` (direction = spike direction;
  detail overlap and bar count; `start_bar` = first bar of the overlapping run).
  - Confirm: next bar overlap is still `>= channel_min_overlap_pct`; sets the
    channel context flag.
  - Invalidate: next bar overlap below the threshold; channel cooldown starts
    and the counter resets (a later attempt is allowed after cooldown).

Day-type mapping: `spike_and_channel_bull` / `spike_and_channel_bear` use the
confirmed spike and channel context flags plus trend direction.

### 4.3 `wedge`

Config: `wedge_push_retrace_pct` (76.4), `pattern_timeout_bars` (12).

Uses the last **6 confirmed swings** (alternating high/low).

- **Rising wedge** (swing kinds `low, high, low, high, low, high`):
  `L0 < L1 < L2` and `H1 < H2 < H3`; pullback ratios
  `(H1-L1)/(H1-L0) <= 76.4%` and `(H2-L2)/(H2-L1) <= 76.4%`; slopes per bar
  satisfy `slope(L0,L2) > slope(H1,H3)` (lines converge upward). Direction
  `bear`. Provisional on the confirmation bar of `H3`; detail `third_extreme =
  H3`, `second_high`, `first_high`.
  - Confirm: a later bar closes below `H3`.
  - Invalidate: close above `H3` or timeout.
- **Falling wedge** (kinds `high, low, high, low, high, low`):
  `H0 > H1 > H2` and `L1 > L2 > L3`; pullback ratios
  `(H1-L1)/(H0-L1) <= 76.4%` and `(H2-L2)/(H1-L2) <= 76.4%`; slopes per bar
  `slope(H0,H2) < slope(L1,L3)` (converge downward). Direction `bull`.
  Provisional on confirmation of `L3`; detail `third_extreme = L3`,
  `second_low`, `first_low`.
  - Confirm: later close above `L3`; invalidate: close below `L3` or timeout.

Continuation wedges (wedge flags) are not distinguished in v0; the label
direction is the expected resolution side. One label per 6-swing signature.

### 4.4 `double_top` / `double_bottom`

Config: `double_top_tolerance_atr` (0.25), `double_top_max_span_bars` (30),
`double_reverse_min_atr` (0.5), `pattern_timeout_bars` (12).

Uses the last 3 confirmed swings.

- `double_top` (kinds `high, low, high`): index distance between the two highs
  `<= double_top_max_span_bars` and `|H2-H1| <= double_top_tolerance_atr *
  atr_eff`. Direction `bear`; provisional on confirmation of the second high;
  `start_bar` = first high; detail `neckline` = intervening low, `top` = max of
  the two highs, `tolerance_price`.
  - Confirm: close `< neckline` and `top - close >= double_reverse_min_atr *
    atr_eff`.
  - Invalidate: close `> top + tolerance_price` or timeout.
- `double_bottom` (kinds `low, high, low`): mirror; direction `bull`; neckline =
  intervening high; `bottom` = min of the two lows.
  - Confirm: close `> neckline` and `close - bottom >= double_reverse_min_atr *
    atr_eff`.
  - Invalidate: close `< bottom - tolerance_price` or timeout.

### 4.5 `failed_breakout`

Config: `breakout_lookback_bars` (12), `breakout_buffer_atr` (0.1),
`breakout_follow_bars` (1), `fail_window_bars` (3), `breakout_cooldown_bars` (3).

Prior range = highs/lows of the `breakout_lookback_bars` bars **before** the
current bar. A breakout candidate is recorded when close `> prior_high +
breakout_buffer_atr * atr_eff` (bull) or `< prior_low - buffer` (bear); it
expires after `fail_window_bars` bars. A failure is eligible only after at least
`breakout_follow_bars` bars from the breakout bar. If, within the window, a bar
closes back inside the prior range (bull failure: `close <= range_high`; bear:
`close >= range_low`), a `failed_breakout` is provisional on that failure bar.
Direction = breakout side (`bull` = failed upside/bull trap; `bear` = failed
downside/bear trap). `start_bar` = breakout bar; detail `range_high`,
`range_low`, `breakout_bar`.

- Confirm: next bar close remains inside/beyond the failure side (`<= range_high`
  for bull, `>= range_low` for bear).
- Invalidate: next bar close exceeds the failed boundary again (`> range_high`
  for bull, `< range_low` for bear). After resolution, no new candidate is
  recorded for `breakout_cooldown_bars`.

### 4.6 `measured_move`

Config: `measured_move_min_leg_atr` (0.5), `measured_move_max_bars` (20),
`mm_tolerance_pct` (10.0), `pattern_timeout_bars` (12).

Uses the last 3 confirmed swings when no setup is active.

- Bull setup (`low, high, low`): leg `= H1 - L0 >= measured_move_min_leg_atr *
  atr_eff`; target `= L1 + leg`; deadline = setup bar + `measured_move_max_bars`.
- Bear setup (`high, low, high`): leg `= H0 - L1 >= min_leg_atr * atr_eff`;
  target `= H1 - leg`; same deadline.

Target zone `= [target*(1 - tol/100), target*(1 + tol/100)]`. While the setup is
active, a bar whose high reaches the lower edge (bull: `high >= target_low`) or
whose low reaches the upper edge (bear: `low <= target_high`) makes
`measured_move` provisional (direction bull/bear, `start_bar` = first swing of
the leg, detail `target`, `target_low`, `target_high`). The setup is consumed.

- Confirm: next bar close is at/inside the target side (`>= target_low` for
  bull, `<= target_high` for bear).
- Invalidate: next close fails that condition, or timeout. (Setup expires at
  its deadline without a label.)

### 4.7 `major_trend_reversal`

Config: `mtr_min_leg_atr` (1.0), `reversal_leg_min_atr` (1.5),
`reversal_retrace_pct` (61.8), `pattern_timeout_bars` (12).

Uses the last 3 confirmed swings.

- Bullish MTR (kinds `high, low, high`): prior down leg `H0 - L >=
  mtr_min_leg_atr * atr_eff`; reversal leg `H2 - L >= reversal_leg_min_atr *
  atr_eff`; retracement `(H2 - L) / (H0 - L) * 100 >= reversal_retrace_pct`.
  Direction `bull`; provisional on confirmation of `H2`; `start_bar` = `L`;
  detail `prior_low = L`, `reversal_high = H2`.
  - Confirm: close `> reversal_high`; invalidate: close `< prior_low` or timeout.
- Bearish MTR (kinds `low, high, low`): mirror (prior up leg, reversal down);
  direction `bear`; detail `prior_high`, `reversal_low`; confirm close
  `< reversal_low`; invalidate close `> prior_high` or timeout.

### 4.8 `trend_line_break`

Config: `line_break_atr` (0.25), `pattern_timeout_bars` (12).

Evaluated on every bar after swing update, using the last two confirmed swings
of the relevant kind.

- Rising support (two lows with `L2.price > L1.price`): projected line at bar
  `t` is `L2 + slope*(t - index(L2))` with `slope = (L2-L1)/(index2-index1)`.
  Provisional `trend_line_break` direction `bear` when
  `close < line(t) - line_break_atr * atr_eff`; `start_bar` = first low; detail
  anchor price/index, slope, break bar.
  - Confirm: next close `< line(t+1)`; invalidate: next close `>= line(t+1)`.
- Falling resistance (two highs with `H2.price < H1.price`): mirror; direction
  `bull`; provisional when `close > line(t) + line_break_atr * atr_eff`; confirm
  next close `> line(t+1)`; invalidate `<= line(t+1)`.

One label per anchor pair signature. A bare `trend_line` id is not emitted in
v0 (the chart wording id is out of scope).

### 4.9 `major_bull_surprise` / `major_bear_surprise`

Config: `surprise_range_mult` (2.0), `strong_body_ratio` (0.6),
`stall_range_max_atr` (1.0), `surprise_invalidate_retrace_pct` (50.0),
`pattern_timeout_bars` (12).

Requires the previous bar's span `<= stall_range_max_atr * atr_eff`, current span
`>= surprise_range_mult * atr_eff`, and `body_ratio >= strong_body_ratio`.
Direction = current bar direction. Provisional on that bar (`start_bar` = bar);
detail `high`, `low`, `close`, `range_atr`. Canonical ids: v0 emits
`major_bull_surprise` and `major_bear_surprise`; taxonomy v1.3 has no
`bull_surprise` id and the bare `bear_surprise` id is reserved for chart wording
(never invented from bars).

- Confirm: next close continues in direction beyond the surprise close (bull:
  `close > surprise_close`; bear: `close < surprise_close`).
- Invalidate: next close retraces beyond `surprise_invalidate_retrace_pct` of the
  surprise range from its high (bull) or low (bear), or timeout.

### 4.10 `h1`, `h2`, `l1`, `l2` (pullback counts)

Config: `ema_flat_slope_atr` (0.5), `pattern_timeout_bars` (12).

- Bull regime (`ema_slope_atr > ema_flat_slope_atr`): each confirmed swing **low**
  increments the bull pullback counter. Count 1 -> `h1`, count 2 -> `h2`
  (higher counts emit nothing). Provisional on the swing-low confirmation bar;
  `start_bar` = pivot low; direction `bull`; detail pivot bar's `high`/`low`.
  - Confirm: later close `> pivot_high` (the pivot low bar's high).
  - Invalidate: later close `< pivot_low` or timeout.
  - Counter resets to 0 when the regime is not bull, and after `h2` when a new
    confirmed swing high arrives.
- Bear regime (`ema_slope_atr < -ema_flat_slope_atr`): confirmed swing **high**
  increments the bear counter -> `l1`/`l2`; direction `bear`; confirm later
  close `< pivot_low`; invalidate later close `> pivot_high` or timeout; resets
  symmetrically.

### 4.11 Broad / tight channel mapping

Taxonomy v1.3 has no separate `tight_channel` event id. The engine maps channel
width to existing day-type ids (§5): **tight channel** = small-pullback trend
(`small_pullback_bull_trend` / `small_pullback_bear_trend`, pullback depth
`<= small_pullback_depth_pct`); **broad channel** = `broad_bull_channel` /
`broad_bear_channel` (pullback depth between `small_pullback_depth_pct` and
`broad_pullback_depth_pct`); the generic `channel` event (§4.2) carries the
phase. No new taxonomy ids are introduced.

## 5. Day-type classifier and checkpoints

### 5.1 Features (bars 0..current only)

- `net_change_atr = (close_t - open_0) / atr_eff`.
- `close_pos = (close_t - low) / (high - low)` (0.5 if range is zero).
- `efficiency = |close_t - open_0| / sum(|close_i - close_{i-1}|)` (clamped
  0..1).
- `ema_slope_atr` (§2.1).
- First hour = first `min(first_hour_bars, bars_seen)` bars:
  `first_hour_change_norm = clamp((first_hour_close - open_0) / first_hour_span,
  -1..1)` (0 if span 0); `first_hour_pos = (first_hour_close - first_hour_low) /
  first_hour_span` (0.5 if span 0).
- `range_atr = (high - low) / atr_eff`.
- `pullback_pct`: if `close_t >= open_0`, max drawdown from the running high
  (`max(peak - low_i)`) as a percentage of session range; else mirror max rally
  from running low. Clamped 0..100.
- `reversal_retrace_bull_pct = (close_t - first_hour_low) / (open_0 -
  first_hour_low) * 100` when the denominator is positive (else 0);
  `reversal_retrace_bear_pct` mirror with `(first_hour_high - close_t) /
  (first_hour_high - open_0) * 100`.
- Pattern context booleans from §4: confirmed spike/channel per direction,
  whether a range was seen (begin opened), and confirmed range breakout
  direction.

### 5.2 Scores

Each component is clamped to 0..1. Let `zone = trend_close_zone_pct/100`,
`flat = ema_flat_slope_atr`, and `T(v, th) = clamp(v / th, 0, 1)` (0 if `th <= 0`):

- `bull_dir = T(net_change_atr, range_max_atr)`, `bear_dir = T(-net_change_atr, range_max_atr)`
- `bull_ema = T(ema_slope_atr, flat)`, `bear_ema = T(-ema_slope_atr, flat)`,
  `flat_ema = 1 - T(|ema_slope_atr|, flat)`
- `trend_eff = T(efficiency, min_trend_fraction)`, `range_low = 1 - trend_eff`
- `bull_close = clamp((close_pos - (1-zone))/zone, 0, 1)`,
  `bear_close = clamp((zone - close_pos)/zone, 0, 1)` (0 if zone 0)
- `range_within = 1 if range_atr <= range_max_atr else 0`
- `small_pb = clamp(1 - T(pullback_pct, small_pullback_depth_pct), 0, 1)`
- `broad_pb = clamp((pullback_pct - small_pullback_depth_pct) /
  (broad_pullback_depth_pct - small_pullback_depth_pct), 0, 1)` (0 if bounds
  equal)
- `retrace_bull = T(reversal_retrace_bull_pct, reversal_retrace_pct)`,
  `retrace_bear` mirror
- `early_up = clamp(first_hour_change_norm, 0, 1)`,
  `early_down = clamp(-first_hour_change_norm, 0, 1)`
- `fh_bull = clamp((first_hour_pos - (1-zone))/zone, 0, 1)`,
  `fh_bear = clamp((zone - first_hour_pos)/zone, 0, 1)`

Raw score = mean of the listed components:

| Day type | Components |
|---|---|
| `bull_trend_from_open` | early_up, fh_bull, bull_ema, bull_close, trend_eff, bull_dir |
| `bear_trend_from_open` | early_down, fh_bear, bear_ema, bear_close, trend_eff, bear_dir |
| `spike_and_channel_bull` | spike_bull, channel_bull, bull_dir |
| `spike_and_channel_bear` | spike_bear, channel_bear, bear_dir |
| `small_pullback_bull_trend` | bull_ema, bull_dir, bull_close, trend_eff, small_pb |
| `small_pullback_bear_trend` | bear_ema, bear_dir, bear_close, trend_eff, small_pb |
| `trading_range` | flat_ema, range_low, range_within, 1 - max(bull_dir, bear_dir) |
| `bull_trending_trading_range` | range_seen, bull_dir, bull_ema |
| `bear_trending_trading_range` | range_seen, bear_dir, bear_ema |
| `broad_bull_channel` | bull_ema, bull_dir, broad_pb |
| `broad_bear_channel` | bear_ema, bear_dir, broad_pb |
| `trend_reversal_to_bull` | early_down, bull_dir, bull_close, retrace_bull |
| `trend_reversal_to_bear` | early_up, bear_dir, bear_close, retrace_bear |
| `bull_trend_resumption` | bull_ema, bull_dir, bull_close, range_seen |
| `trading_range_bull_breakout` | range_seen, range_bull_breakout, bull_dir, bull_close |
| `trading_range_bear_breakout` | range_seen, range_bear_breakout, bear_dir, bear_close |
| `other` | `clamp(1 - max(other raw scores), 0, 1)` |

Add `other_day_type_score` (0.05) to every raw score, normalize by the sum
(if the sum is 0, `other = 1.0`). The reported `score` is the top probability;
`scores` contains all 17 values in fixed `DAY_TYPES` order. These are heuristic
scores, not calibrated probabilities; S7 measures them.

### 5.3 Checkpoints and status

- Checkpoints at `bars_seen in checkpoint_bars` (`6, 12, 24, 36`):
  `checkpoint = "bar_<n>"`, `status = "provisional"`.
- End of session (`bars_seen == session_length`): `checkpoint = "eod"`,
  `status = "final"`. If the session length equals a checkpoint bar, only the
  EOD forecast is emitted on that bar (no duplicate).
- `flip_count` counts changes of the top day type between consecutive forecasts
  of the session. Each forecast is a `DayTypeForecast` output with `bar_index`,
  `day_type`, `score`, `scores`, `status`, `flip_count`.

## 6. Golden vectors

Generated by `scripts/generate_golden_vectors.py` from the pure engine and
stored at `tests/golden/engine_v0.json` (JSON, LF, sorted keys). Each vector has
`name`, `description`, `bars` (`i,o,h,l,c,v`) and `expected_outputs` (serialized
`label` and `day_type` outputs in engine order). The golden test rebuilds the
bundle from the current code and asserts exact equality, and separately reruns
each vector from its serialized bars. Scenarios cover the core set:

- `bull_spike_channel`, `bear_spike_channel`
- `range_breakout_bull`, `failed_breakout_bull`
- `double_top`, `double_bottom`
- `wedge_bearish`
- `trend_line_break_bear`
- `measured_move_bull`
- `h1_h2_bull`
- `mtr_bear`
- `surprise_bull`, `surprise_bear`

## 7. No-look-ahead contract

For any bar series `S` with fixed `session_length`, running the engine on the
prefix `S[:k]` produces exactly the same outputs as filtering the full run's
outputs to bars `<= k-1` (including provisional/confirmed/invalidated updates
and day-type checkpoints). This is tested exhaustively for every prefix of every
golden scenario and additional synthetic series.

## 8. Out of scope for v0 (extend only after core evaluation)

The following taxonomy v1.3 ids are not emitted by engine v0 and have no numeric
definition yet: `truncated_wedge`, `lower_high_double_top`,
`higher_low_double_bottom`, `micro_double_top`, `micro_double_bottom`,
`pullback_50pct`, `channel_line_overshoot`, `body_gap`, `gap`, `ema_gap_bar`,
`climax`, `exhaustive_climax`, `final_flag`, `opening_reversal`, `signal_bar`,
`entry_bar`, `failed_signal`, `outside_outside`, `inside_inside`, `triangle`,
`tight_trading_range`, `head_and_shoulders_top`, `lower_low_double_bottom`,
`midday_reversal`, `bear_surprise` (wording-only), `trend_line` (bare line),
`low_4`, `measuring_gap`, `breakout`, `buy_the_close`, `sell_the_close`,
`bull_flag`, `bear_flag`. Adding any of these requires a spec entry, unit tests,
golden-vector update, and must use an existing taxonomy v1.3 id (no new ids
without ADR + migration table).
