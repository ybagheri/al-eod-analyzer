# AGENTS.md — rules for any coding agent working on al-eod-analyzer

Plan of record: `docs/PLAN_V2.md` (it supersedes `docs/MASTER_PROMPT.md` wherever they conflict) (read the current step only after reading this file). Status: `docs/STATUS.yaml`.

## Non-negotiables
1. Talk to the user in **Persian**; code, docs, ADRs, commits, JSON in **English**.
2. Re-read this file and `docs/STATUS.yaml` at session start and every ~40 tool calls.
3. Do **one step at a time**; never start the next step before the current Definition of Done is evidenced in `docs/evidence/<step>.md`.
4. Do not change, skip, reorder, or relax the plan without an ADR **and** the user's explicit approval. If blocked: stop and ask in Persian; never improvise silently.
5. Gate before every commit: `python -m tasks check` (with `.venv` on PATH). Commit format: `S<k>: <summary>`. Update `HANDOFF.md` and `STATUS.yaml` before each commit. No `--no-verify`.
6. Work on branch `step/S<k>-<name>`; merge to `main` only after the user approves; tag `S<k>-done`.
7. Never write response JSON by hand or via PowerShell; use `brooks write-response`.
8. Never overwrite human-reviewed or gold labels; never run `brooks extract --clobber-reviewed`.
9. Gold-Test is frozen and may be read only by logged `brooks evaluate --split test` runs. No tuning on it.
10. No new taxonomy ids outside ADR + migration table. Taxonomy is v1.3.
11. The repo is **public** (user decision). Never commit images, market data, `data/`, `config/local.yaml`, secrets, or personal paths; `scripts/public_safety_scan.py` must pass (gate + CI, including full history). Never rewrite history without approval.
12. No profitability claims. Report real numbers with confidence intervals, or "insufficient data".
13. No paid/online API assumptions. File-exchange vision is the default.
14. **R-FINISH:** finish the labeling work already started (pending ~55 requests, pending reviews) first. **R-NEW:** any new chart sent to vision must have a date inside broker-data coverage, newest block first. Charts used to design the taxonomy/prompt never enter Gold-Test.

## Stop and wait at these USER CHECKPOINTS
B MT5 M5 export (symbol, coverage, CSV) · C similarity gate STOP outcome · D ambiguous dates · E each 25-chart Gold-Test review block · F end of engine iteration · plus: a flagged item in the public-safety history scan. (Checkpoint A is retired.)

## If you notice you deviated
Say so immediately in Persian, revert, and record it in the evidence file.

## Data rules (added by user decision)
- **R-DATE (2026-12-19, option (a) of CHECKPOINT E #2):** one image content can appear in the manifest under several filename dates. Non-trading candidates are always dropped (`resolve_manifest_dates()` in `src/brooks_lab/application/extraction.py`); two-valid-day ties are reported, never guessed. Do not hand-edit a label date without a reviewer decision; the sanctioned path is `brooks review-apply`.
- **R-DATE update (2026-12-20, CHECKPOINT E #3):** the 8 block-3 two-valid-day ties (charts 51, 54, 55, 60, 63, 65, 70, 75) were reviewed and accepted **as-extracted** (manifest `ok`-record date kept; no override). Same handling as block 2: keep the `ok`-record date, report the tie, no ADR.
- **R-DATE update (2026-12-21):** two more two-valid-day ties in the Silver-Dev queue/labels (`ea6ea1a91f91`: `2025-11-26` ok vs `2025-12-01` duplicate; `394315b6efcc`: `2026-01-02` ok vs `2026-01-05` duplicate) are handled like prior ties: keep the manifest `ok`-record date as extracted, report the duplicate, no override/ADR.
- **R-PIVOT (2026-12-21, user directive):** after the queue reached 306/306 filled pairs and 0 pending (8 new Silver-Dev labels added, sample 114/300 labeled, 186 new pending), stop iterating the Silver-Dev `image_id` list and do not queue more charts automatically. Silver-Dev labeling is paused; S6 / engine v0 (`PATTERN_SPEC.md`) is parallel with S5 in `PLAN_V2.md` and is the forward work. Resume labeling only on explicit user request.
- **R-SAMPLE (2026-12-20, S5.1):** Silver-Dev new charts come only from `artifacts/sample_silver_dev.json` / index `artifacts/samples/silver-dev.json`, newest block first (3-month blocks anchored at `splits.test_start_date=2026-03-05`). Do not rebuild the sample mid-labeling; it was built excluding `scope_ok=false`, unresolved bronze-flagged charts, date-conflict labels and `needs_review=true` labels. Bronze sanity flags are contextual `not_comparable` checks (ADR-015), never label corrections; thresholds live under `bronze.*` in `config/default.yaml`. Sample membership is fixed; 114/300 labels present on 2026-12-21.
- **Engine rule (S6 v0, 2026-12-21):** `docs/PATTERN_SPEC.md` is the numeric bar-based reference for `src/brooks_lab/engine/`; all tunables live under `engine.*` in `config/default.yaml`; the engine stays stdlib-only, pure, deterministic, config-driven, and zero-look-ahead (guarded by `tests/test_engine_purity.py`, exhaustive prefix tests and hypothesis). Taxonomy ids are v1.3 only (no new ids); golden vectors are `tests/golden/engine_v0.json`, regenerated with `python scripts/generate_golden_vectors.py` (use `--check` in review). Never tune the engine on Gold-Test; evaluation belongs to S7.
- **Evaluation rule (S7, 2026-12-22):** `brooks evaluate --split test` is the only sanctioned way to read Gold-Test; it checks `artifacts/eval_runs.jsonl` before loading any test label/bar and allows only one test run per `ENGINE_VERSION` (currently consumed for `S6-engine-v0`). Do not bypass the CLI or reset the run log to rerun the test split; a new candidate needs a new `ENGINE_VERSION`. `brooks tune` is dev-only (no `--split` option), date-blocked CV, must log every trial to `artifacts/tune_trials.jsonl`, and never edits `config/default.yaml` automatically. `docs/EVAL_REPORT.md` is auto-generated by `brooks evaluate`; do not edit it by hand. Report numbers with CIs and mark n < 15 as insufficient data.

## Environment (details in `docs/PLAN_V2.md` §0A; real paths only in git-ignored `config/local.yaml`)
Windows + Alpari MT5. Symbols: `US500` (CFD), `SP500Z6` (futures, expires ~Dec 2026 — export early, archive raw CSVs). MT5 access is **read-only export only**: never trade, never change terminal/account settings, never delete or edit other files in the MT5 folders.
