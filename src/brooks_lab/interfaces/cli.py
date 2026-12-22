"""Command-line interface for Brooks Lab.

Phase 2 adds ``schema-export``; later phases add ``extract`` etc.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import typer

from brooks_lab import __version__
from brooks_lab.application.extraction import ExtractionPromptBuilder, ExtractionService
from brooks_lab.application.ingestion import ImageIngestionService, compute_stats
from brooks_lab.domain.labels import LABEL_SCHEMA_VERSION, DayLabel
from brooks_lab.domain.title_taxonomy import map_title, parse_filename
from brooks_lab.infrastructure.label_store import load_migrations
from brooks_lab.infrastructure.queue_guard import queue_dirty
from brooks_lab.infrastructure.settings import load_ingestion_settings
from brooks_lab.infrastructure.taxonomy import load_taxonomy
from brooks_lab.infrastructure.vision import (
    AnthropicVisionClient,
    FakeVisionClient,
    FileExchangeVisionClient,
    VisionClient,
)
from brooks_lab.interfaces.contact_sheet import render_contact_sheet

app = typer.Typer(
    name="brooks",
    help="Al EOD Analyzer: Brooks-style EOD chart labelling and pattern engine.",
    no_args_is_help=False,
)


def _print_version() -> None:
    typer.echo(f"brooks {__version__}")


@app.callback(invoke_without_command=True)
def _callback(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        help="Show the version and exit.",
        is_eager=True,
    ),
) -> None:
    """Global options callback."""
    if version:
        _print_version()
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit()


@app.command()
def version() -> None:
    """Show the version and exit."""
    _print_version()


@app.command(name="write-response")
def write_response(
    image_id: str = typer.Argument(..., help="Target image id (must be in the manifest)."),
    file: Path | None = typer.Option(
        None,
        "--file",
        help="Response JSON file to validate and write; omit to read stdin.",
    ),
    queue_dir: Path = typer.Option(
        Path("artifacts/extraction_queue"), "--queue-dir", help="File-exchange queue."
    ),
    manifest: Path = typer.Option(
        Path("artifacts/manifest.json"), "--manifest", help="Manifest to read."
    ),
    labels_dir: Path = typer.Option(
        Path("artifacts/labels"), "--labels-dir", help="Labels dir (review check)."
    ),
    taxonomy_file: Path = typer.Option(
        Path("config/taxonomy.yaml"), "--taxonomy-file", help="Frozen taxonomy."
    ),
    replace: bool = typer.Option(
        False, "--replace", help="Allow overwriting an existing response."
    ),
) -> None:
    """Validate one compact v3 response and write it into the queue (gated)."""
    import sys

    from brooks_lab.application.response_writer import ResponseWriteError, ResponseWriter

    text = file.read_text(encoding="utf-8-sig") if file is not None else sys.stdin.read()
    loaded = ImageIngestionService.read_manifest(manifest)
    writer = ResponseWriter(
        queue_dir=queue_dir,
        manifest=loaded,
        taxonomy=load_taxonomy(taxonomy_file),
        labels_dir=labels_dir,
    )
    try:
        result = writer.write(text, image_id, replace=replace)
    except ResponseWriteError as exc:
        typer.echo(f"REJECTED: {exc}")
        raise typer.Exit(code=1) from exc
    suffix = " (replaced)" if result.replaced else ""
    typer.echo(f"wrote {result.path}{suffix}")


@app.command()
def ingest(
    data_dir: Path = typer.Option(
        Path("data"), "--data-dir", help="Folder with chart screenshots."
    ),
    manifest: Path = typer.Option(
        Path("artifacts/manifest.json"), "--manifest", help="Manifest JSON to write."
    ),
    config_file: Path = typer.Option(
        Path("config/default.yaml"), "--config", help="YAML config with thresholds."
    ),
    review_dir: Path = typer.Option(
        Path("artifacts/review"), "--review-dir", help="Folder for the contact sheet."
    ),
) -> None:
    """Scan images, write the manifest, and regenerate the contact sheet."""
    settings = load_ingestion_settings(config_file)
    service = ImageIngestionService(settings=settings)
    result = service.scan_and_write(data_dir, manifest)
    stats = compute_stats(result)
    sheet = render_contact_sheet(result.records, stats, review_dir / "contact_sheet.html", data_dir)
    typer.echo(
        f"ingested {stats.total} images "
        f"(ok={stats.ok} duplicates={stats.duplicates} "
        f"corrupt={stats.corrupt} tiny={stats.tiny}) -> {manifest}"
    )
    typer.echo(f"contact sheet -> {sheet}")


@app.command(name="manifest-stats")
def manifest_stats(
    manifest: Path = typer.Option(
        Path("artifacts/manifest.json"), "--manifest", help="Manifest JSON to read."
    ),
    output: Path = typer.Option(
        Path("artifacts/ingestion_stats.json"),
        "--output",
        help="Stats JSON to write.",
    ),
) -> None:
    """Print and save aggregate statistics for an existing manifest."""
    service = ImageIngestionService()
    loaded = service.read_manifest(manifest)
    stats = compute_stats(loaded)
    service.write_stats(stats, output)
    typer.echo(
        f"total={stats.total} ok={stats.ok} duplicates={stats.duplicates} "
        f"corrupt={stats.corrupt} tiny={stats.tiny}"
    )
    typer.echo(f"date range: {stats.date_min}..{stats.date_max}")
    typer.echo(f"missing dates: {[d.isoformat() for d in stats.missing_dates]}")
    typer.echo(f"formats: {stats.formats} widths: {stats.width_buckets}")
    typer.echo(f"stats -> {output}")


@app.command(name="schema-export")
def schema_export(
    output: Path = typer.Option(
        Path("artifacts/label_schema.json"),
        "--output",
        help="JSON Schema file to write.",
    ),
) -> None:
    """Export the DayLabel JSON Schema (label schema v1)."""
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": LABEL_SCHEMA_VERSION,
        "day_label": DayLabel.model_json_schema(),
    }
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    typer.echo(f"label schema v{LABEL_SCHEMA_VERSION} -> {output}")


@app.command(name="title-map")
def title_map(
    manifest: Path = typer.Option(
        Path("artifacts/manifest_batch1.json"),
        "--manifest",
        help="Ingestion manifest with batch-1 records.",
    ),
    output: Path = typer.Option(
        Path("artifacts/title_map_batch1.json"),
        "--output",
        help="Provisional title-to-taxonomy map to write.",
    ),
) -> None:
    """Map batch-1 filename titles to provisional taxonomy ids (ADR-010)."""
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    mapped: list[dict[str, object]] = []
    unmapped_titles: list[str] = []
    for record in payload.get("records", []):
        filename = str(record["filename"])
        title, date = parse_filename(filename)
        match = map_title(title)
        if match.day_type is None:
            unmapped_titles.append(title)
        mapped.append(
            {
                "image_id": record["image_id"],
                "filename": filename,
                "date": date,
                "title": title,
                "day_type": match.day_type.value if match.day_type else None,
                "events": [kind.value for kind in match.events],
            }
        )
    covered = sum(1 for entry in mapped if entry["day_type"] is not None)
    summary = {
        "total": len(mapped),
        "day_type_covered": covered,
        "unmapped_titles": sorted(set(unmapped_titles)),
    }
    output.write_text(
        json.dumps({"summary": summary, "records": mapped}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    typer.echo(
        f"title-mapped {len(mapped)} "
        f"(day_type covered {covered}, unmapped titles {len(unmapped_titles)}) -> {output}"
    )


@app.command()
def extract(
    provider: str = typer.Option(
        "file", "--provider", help="Vision provider: file|fake|anthropic."
    ),
    limit: int | None = typer.Option(None, "--limit", help="Max images to process."),
    resume: bool = typer.Option(True, "--resume/--no-resume", help="Skip valid existing labels."),
    model_id: str = typer.Option("manual", "--model-id", help="Model id recorded in extractions."),
    data_dir: Path = typer.Option(
        Path("data"), "--data-dir", help="Folder with chart screenshots."
    ),
    manifest: Path = typer.Option(
        Path("artifacts/manifest.json"), "--manifest", help="Manifest to read."
    ),
    labels_dir: Path = typer.Option(
        Path("artifacts/labels"), "--labels-dir", help="Labels to write."
    ),
    queue_dir: Path = typer.Option(
        Path("artifacts/extraction_queue"), "--queue-dir", help="File-exchange queue."
    ),
    failed_dir: Path = typer.Option(
        Path("artifacts/labels_failed"), "--failed-dir", help="Quarantine dir."
    ),
    history_dir: Path = typer.Option(
        Path("artifacts/labels_history"), "--history-dir", help="Review history dir."
    ),
    gold_file: Path = typer.Option(
        Path("artifacts/gold_set.json"), "--gold-file", help="Gold registry."
    ),
    clobber_reviewed: bool = typer.Option(
        False,
        "--clobber-reviewed",
        help="Allow re-extraction over labels that have review history.",
    ),
    prompt_file: Path = typer.Option(
        Path("config/prompts/extract_v2.md"), "--prompt-file", help="Prompt template."
    ),
    taxonomy_file: Path = typer.Option(
        Path("config/taxonomy.yaml"), "--taxonomy-file", help="Frozen taxonomy."
    ),
    migrations_file: Path = typer.Option(
        Path("config/taxonomy_migrations.yaml"),
        "--migrations-file",
        help="Legacy id migration table.",
    ),
    allow_dirty: bool = typer.Option(
        False,
        "--allow-dirty",
        help="Run even with uncommitted changes under the extraction queue.",
    ),
    fill_only: bool = typer.Option(
        False,
        "--fill-only",
        help="Only scan manifest records that already have a queue response "
        "(R-FINISH conversion pass; never creates new request files).",
    ),
) -> None:
    """Extract DayLabels for manifest images (file-exchange needs two passes)."""
    loaded = ImageIngestionService.read_manifest(manifest)
    if fill_only:
        filled = {p.name.replace(".response.json", "") for p in queue_dir.glob("*.response.json")}
        records = [r for r in loaded.records if r.image_id in filled]
        loaded = loaded.model_copy(update={"records": records})
        typer.echo(f"fill-only: {len(records)} record(s) with an existing response")
    taxonomy = load_taxonomy(taxonomy_file)
    migrations = load_migrations(migrations_file)
    if queue_dirty(queue_dir) and not allow_dirty:
        typer.echo(
            "refusing to run: uncommitted changes under the extraction queue; "
            "commit them (or pass --allow-dirty)."
        )
        raise typer.Exit(code=1)
    builder = ExtractionPromptBuilder(prompt_file, taxonomy)
    if provider == "file":
        client: VisionClient = FileExchangeVisionClient(queue_dir=queue_dir, model_id=model_id)
    elif provider == "fake":
        client = FakeVisionClient(model_id=model_id)
    elif provider == "anthropic":
        client = AnthropicVisionClient(model_id=model_id)
    else:
        raise typer.BadParameter(f"unknown provider: {provider}")
    service = ExtractionService(
        manifest=loaded,
        data_dir=data_dir,
        labels_dir=labels_dir,
        failed_dir=failed_dir,
        client=client,
        prompt_builder=builder,
        provider=provider,
        history_dir=history_dir,
        gold_path=gold_file,
        clobber_reviewed=clobber_reviewed,
        migrations=migrations,
        taxonomy_version=taxonomy.taxonomy_version,
    )
    report = service.run(limit=limit, resume=resume)
    report_path = Path("artifacts/review/extraction_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    typer.echo(
        f"scanned={report.scanned} labeled={report.labeled} skipped={report.skipped} "
        f"pending={report.pending} quarantined={report.quarantined} "
        f"valid_rate={report.valid_rate:.2f}"
    )
    typer.echo(f"day types: {report.day_type_counts}")
    typer.echo(f"events: {report.event_counts}")
    if report.warnings:
        typer.echo(f"warnings: {report.warnings}")
    typer.echo(f"report -> {report_path}")


@app.command(name="extract-batch")
def extract_batch(
    tier: str = typer.Argument(..., help="Label tier, e.g. silver-dev."),
    n: int = typer.Option(6, "--n", min=1, max=12, help="Charts per turn (4-6 recommended)."),
    manifest: Path = typer.Option(
        Path("artifacts/manifest.json"), "--manifest", help="Manifest to read."
    ),
    sample_file: Path | None = typer.Option(
        None,
        "--sample-file",
        help="Tier sample file (stratified order); default artifacts/samples/<tier>.json|txt.",
    ),
    queue_dir: Path = typer.Option(
        Path("artifacts/extraction_queue"), "--queue-dir", help="File-exchange queue."
    ),
    labels_dir: Path = typer.Option(Path("artifacts/labels"), "--labels-dir", help="Labels dir."),
    history_dir: Path = typer.Option(
        Path("artifacts/labels_history"), "--history-dir", help="Review history dir."
    ),
    prompt_file: Path = typer.Option(
        Path("config/prompts/extract_v3.md"), "--prompt-file", help="Prompt template."
    ),
    taxonomy_file: Path = typer.Option(
        Path("config/taxonomy.yaml"), "--taxonomy-file", help="Frozen taxonomy."
    ),
    model_id: str = typer.Option("manual", "--model-id", help="Model id for requests."),
) -> None:
    """Print the next N request prompts for one labeling turn (compact v3)."""
    from brooks_lab.application.extraction import BatchService
    from brooks_lab.infrastructure.vision import FileExchangeVisionClient

    if sample_file is None:
        for candidate in (
            Path("artifacts/samples") / f"{tier}.json",
            Path("artifacts/samples") / f"{tier}.txt",
        ):
            if candidate.is_file():
                sample_file = candidate
                break
    builder = ExtractionPromptBuilder(prompt_file, load_taxonomy(taxonomy_file))
    service = BatchService(
        manifest=ImageIngestionService.read_manifest(manifest),
        labels_dir=labels_dir,
        queue_dir=queue_dir,
        history_dir=history_dir,
        sample_file=sample_file,
        prompt_builder=builder,
        model_id=model_id,
    )
    batch = service.candidates()[:n]
    pending = service.pending_responses()
    typer.echo(
        f"tier={tier} sample={'yes' if sample_file else 'manifest-fallback'} "
        f"pending_responses={len(pending)}"
    )
    if pending:
        typer.echo(f"awaiting responses: {pending}")
    client = FileExchangeVisionClient(queue_dir=queue_dir, model_id=model_id)
    for request in batch:
        client.write_request(request.image_id, request.prompt)
        typer.echo(f"===== PROMPT {request.image_id} ({request.filename} {request.date_iso}) =====")
        typer.echo(request.prompt)
    typer.echo(
        f"batch: {len(batch)} request(s) written -> {queue_dir}. "
        "Label each in one turn, submit with 'brooks write-response <id> --file <f>', "
        "then convert with 'brooks extract'."
    )


@app.command(name="scope-report")
def scope_report(
    manifest: Path = typer.Option(
        Path("artifacts/manifest.json"), "--manifest", help="Manifest to read."
    ),
    labels_dir: Path = typer.Option(Path("artifacts/labels"), "--labels-dir", help="Labels dir."),
    migrations_file: Path = typer.Option(
        Path("config/taxonomy_migrations.yaml"),
        "--migrations-file",
        help="Legacy id migration table.",
    ),
    output: Path = typer.Option(
        Path("artifacts/scope_report.json"), "--output", help="Scope report JSON to write."
    ),
) -> None:
    """Aggregate the P11 scope filter over stored labels."""
    from brooks_lab.application.review import compute_scope_report, load_labels_for_manifest

    loaded = ImageIngestionService.read_manifest(manifest)
    labels = load_labels_for_manifest(loaded, labels_dir, load_migrations(migrations_file))
    report = compute_scope_report(labels)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    typer.echo(
        f"total={report.total} in_scope={report.in_scope} "
        f"out_of_scope={report.out_of_scope} unstamped={report.unstamped} -> {output}"
    )
    for image_id in report.out_of_scope_ids:
        typer.echo(f"out: {image_id} ({report.notes.get(image_id, '')})")


@app.command(name="extract-status")
def extract_status(
    manifest: Path = typer.Option(
        Path("artifacts/manifest.json"), "--manifest", help="Manifest to read."
    ),
    labels_dir: Path = typer.Option(Path("artifacts/labels"), "--labels-dir", help="Labels dir."),
    queue_dir: Path = typer.Option(
        Path("artifacts/extraction_queue"), "--queue-dir", help="File-exchange queue."
    ),
    failed_dir: Path = typer.Option(
        Path("artifacts/labels_failed"), "--failed-dir", help="Quarantine dir."
    ),
) -> None:
    """Show extraction progress across manifest, labels, queue, and failures."""
    loaded = ImageIngestionService.read_manifest(manifest)
    manifest_ids = {r.image_id for r in loaded.records}
    labels = {p.stem for p in labels_dir.glob("*.json")} if labels_dir.is_dir() else set()
    requests = (
        {p.name.replace(".request.json", "") for p in queue_dir.glob("*.request.json")}
        if queue_dir.is_dir()
        else set()
    )
    responses = (
        {p.name.replace(".response.json", "") for p in queue_dir.glob("*.response.json")}
        if queue_dir.is_dir()
        else set()
    )
    failed = (
        {p.name.replace(".error.json", "") for p in failed_dir.glob("*.error.json")}
        if failed_dir.is_dir()
        else set()
    )
    missing = sorted(manifest_ids - labels)
    typer.echo(f"manifest={len(manifest_ids)} labeled={len(manifest_ids & labels)}")
    typer.echo(f"missing={len(missing)} failed={len(failed)}")
    typer.echo(f"queue: requests={len(requests)} responses={len(responses)}")
    if missing:
        typer.echo(f"missing ids: {missing}")


@app.command(name="review-queue")
def review_queue(
    manifest: Path = typer.Option(
        Path("artifacts/manifest.json"), "--manifest", help="Manifest to read."
    ),
    data_dir: Path = typer.Option(
        Path("data"), "--data-dir", help="Folder with chart screenshots."
    ),
    labels_dir: Path = typer.Option(Path("artifacts/labels"), "--labels-dir", help="Labels dir."),
    taxonomy_file: Path = typer.Option(
        Path("config/taxonomy.yaml"), "--taxonomy-file", help="Frozen taxonomy."
    ),
    migrations_file: Path = typer.Option(
        Path("config/taxonomy_migrations.yaml"),
        "--migrations-file",
        help="Legacy id migration table.",
    ),
    gold_file: Path = typer.Option(
        Path("artifacts/gold_set.json"), "--gold-file", help="Gold registry."
    ),
    review_dir: Path = typer.Option(
        Path("artifacts/review"), "--review-dir", help="Review pages output."
    ),
    output: Path = typer.Option(
        Path("artifacts/review/review_summary.json"),
        "--output",
        help="Summary JSON to write.",
    ),
) -> None:
    """Build review pages, taxonomy gap report, and label statistics."""
    from brooks_lab.application.review import (
        ReviewService,
        compute_label_stats,
        load_labels_for_manifest,
    )
    from brooks_lab.application.review_queue import build_review_queue
    from brooks_lab.domain.imaging import ImageRecord
    from brooks_lab.interfaces.review_pages import (
        image_rel_for_page,
        render_review_index,
        render_review_page,
    )

    loaded = ImageIngestionService.read_manifest(manifest)
    by_id: dict[str, ImageRecord] = {r.image_id: r for r in loaded.records}
    migrations = load_migrations(migrations_file)
    labels = load_labels_for_manifest(loaded, labels_dir, migrations)
    service = ReviewService(
        labels_dir=labels_dir,
        history_dir=labels_dir.parent / "labels_history",
        gold_path=gold_file,
        migrations=migrations,
    )
    gold = service.load_gold()
    gold_ids = set(gold.image_ids)
    taxonomy = load_taxonomy(taxonomy_file)
    canonical = sorted(taxonomy.day_types | taxonomy.events)
    queue = build_review_queue(labels, canonical)
    stats = compute_label_stats(labels, gold_ids)
    pages_dir = review_dir / "pages"
    for label in labels:
        record = by_id.get(label.image_id)
        filename = record.filename if record else f"{label.image_id}.png"
        page_path = pages_dir / f"{label.image_id}.html"
        render_review_page(
            label,
            image_rel_for_page(page_path, data_dir, filename),
            page_path,
            label.image_id in gold_ids,
            service.history_revisions(label.image_id),
        )
    render_review_index(labels, gold_ids, pages_dir / "index.html")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "review_queue": queue.model_dump(mode="json"),
                "stats": stats.model_dump(mode="json"),
                "gold_ids": sorted(gold_ids),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    typer.echo(f"labels={len(labels)} gold={len(gold_ids)} unmapped={len(queue.items)}")
    typer.echo(f"day types: {stats.day_type_counts}")
    for item in queue.items:
        typer.echo(f"gap: {item.raw_label!r} x{item.count} suggest={item.suggestion}")
    typer.echo(f"pages -> {pages_dir / 'index.html'}")
    typer.echo(f"summary -> {output}")


@app.command(name="review-apply")
def review_apply(
    corrections_file: Path = typer.Argument(..., help="Corrections JSON file."),
    labels_dir: Path = typer.Option(Path("artifacts/labels"), "--labels-dir", help="Labels dir."),
    history_dir: Path = typer.Option(
        Path("artifacts/labels_history"), "--history-dir", help="History dir."
    ),
    gold_file: Path = typer.Option(
        Path("artifacts/gold_set.json"), "--gold-file", help="Gold registry."
    ),
    migrations_file: Path = typer.Option(
        Path("config/taxonomy_migrations.yaml"),
        "--migrations-file",
        help="Legacy id migration table.",
    ),
) -> None:
    """Apply a corrections file (archives history, marks human source)."""
    from brooks_lab.application.review import CorrectionsFile, ReviewService

    service = ReviewService(
        labels_dir=labels_dir,
        history_dir=history_dir,
        gold_path=gold_file,
        migrations=load_migrations(migrations_file),
    )
    corrections = CorrectionsFile.model_validate_json(corrections_file.read_text(encoding="utf-8"))
    result = service.apply_corrections(corrections)
    typer.echo(
        f"{result.image_id}: applied={result.applied} rev={result.revision} "
        f"gold={result.gold} ({result.message})"
    )
    if not result.applied:
        raise typer.Exit(code=1)


@app.command(name="coverage-probe")
def coverage_probe(
    raw_dir: Path = typer.Option(
        Path("data/market/raw"), "--raw-dir", help="Folder with rates_*_M5.csv exports."
    ),
    output: Path = typer.Option(
        Path("artifacts/coverage.json"),
        "--output",
        help="Coverage report JSON to write.",
    ),
    offset_hours_std: int | None = typer.Option(
        None,
        "--offset-hours-std",
        help="Broker server->ET offset in hours for standard time (e.g. -2).",
    ),
    offset_hours_dst: int | None = typer.Option(
        None,
        "--offset-hours-dst",
        help="Broker server->ET offset in hours for daylight time (e.g. -3).",
    ),
    offset_hours: int | None = typer.Option(
        None,
        "--offset-hours",
        help="Deprecated single offset (applied to all days). Use --offset-hours-std/dst instead.",
    ),
) -> None:
    """Probe market-data coverage and write artifacts/coverage.json (S3)."""
    import json
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    import yaml

    from brooks_lab.domain.session_calendar import SessionCalendar
    from brooks_lab.infrastructure.market_bars import CsvMarketBarsRepository

    repo = CsvMarketBarsRepository(raw_dir)
    symbols = repo.symbols()
    if not symbols:
        typer.echo(f"No market data found under {raw_dir}")
        raise typer.Exit(code=1)

    holidays_full: set[date] = set()
    holidays_half: set[date] = set()
    cal_cfg = Path("config/calendar_us.yaml")
    if cal_cfg.exists():
        raw = yaml.safe_load(cal_cfg.read_text(encoding="utf-8")) or {}
        for d in raw.get("holidays_full", []):
            holidays_full.add(_parse_date(d))
        for d in raw.get("holidays_half", []):
            holidays_half.add(_parse_date(d))
    calendar = SessionCalendar(holidays_full=holidays_full, holidays_half=holidays_half)

    # Resolve DST-aware server->UTC offsets (coverage-probe treats server time
    # as UTC; offset is the negative of the broker's UTC offset so that
    # server + offset = real UTC, then astimezone(ET) gives exchange time).
    # Broker follows US DST: UTC+2 standard / UTC+3 daylight => offset -2 / -3.
    if offset_hours_std is None and offset_hours_dst is None:
        offset_h_std = offset_h_dst = offset_hours  # backward-compat single value
    else:
        offset_h_std = offset_hours_std
        offset_h_dst = offset_hours_dst
    offset_std = timedelta(hours=offset_h_std) if offset_h_std is not None else None
    offset_dst = timedelta(hours=offset_h_dst) if offset_h_dst is not None else None
    ET = ZoneInfo("America/New_York")

    def _us_dst(day: date) -> bool:
        if day.month < 3 or day.month > 11:
            return False
        if 3 < day.month < 11:
            return True
        t = _dst_transition(day.year, day.month)
        return day >= t if day.month == 3 else day < t

    def _dst_transition(year: int, month: int) -> date:
        first = date(year, month, 1)
        wd = 6  # Sunday
        offset = (wd - first.weekday()) % 7
        n = 2 if month == 3 else 1
        return first + timedelta(days=offset + 7 * (n - 1))

    def offset_for(day: date) -> timedelta | None:
        if offset_std is None or offset_dst is None:
            return offset_std
        return offset_dst if _us_dst(day) else offset_std

    report: dict[str, Any] = {
        "raw_dir": str(raw_dir),
        "offset_hours_std": offset_h_std,
        "offset_hours_dst": offset_h_dst,
        "offset_hours_legacy": offset_hours,
        "symbols": {},
        "n_cov": None,
        "note": "RTH session completeness via DST-aware broker-time rule (CHECKPOINT B).",
    }

    complete_counts: list[int] = []
    for symbol in symbols:
        cov = repo.coverage(symbol)
        if cov is None:
            continue
        entry: dict[str, Any] = {
            "file": cov.file,
            "sha256": cov.sha256,
            "n_rows": cov.n_rows,
            "first_ts": cov.first_ts.isoformat(sep=" ") if cov.first_ts else None,
            "last_ts": cov.last_ts.isoformat(sep=" ") if cov.last_ts else None,
            "n_days": cov.n_days,
            "n_complete_sessions": cov.n_complete_sessions,
            "missing_weekdays": cov.missing_weekdays,
            "gaps_over_3_days": cov.gaps_over_3_days,
        }
        if cov.first_ts and cov.last_ts:
            n_full = 0
            day = cov.first_ts.date()
            last_day = cov.last_ts.date()
            while day <= last_day:
                if calendar.session_kind(day) == "regular":
                    expected = calendar.bar_count(day)
                    bars = repo.bars_for_day(symbol, day)
                    off = offset_for(day)
                    if off is not None:
                        et_bars = [
                            b.timestamp_server.replace(tzinfo=ZoneInfo("UTC")) + off for b in bars
                        ]
                        et_bars = [b.astimezone(ET) for b in et_bars]
                        in_session = sum(
                            1
                            for b in et_bars
                            if calendar.session_open_et(b.date())
                            <= b
                            < calendar.session_close_et(b.date())
                        )
                        if in_session == expected:
                            n_full += 1
                day = calendar.next_trading_day(day)
            entry["n_complete_sessions"] = n_full
            complete_counts.append(n_full)
        report["symbols"][symbol] = entry

    if complete_counts:
        report["n_cov"] = min(complete_counts)
    report["n_symbols"] = len(symbols)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    typer.echo(f"symbols={len(symbols)} n_cov={report['n_cov']} -> {output}")


@app.command(name="data-check")
def data_check(
    raw_dir: Path = typer.Option(
        Path("data/market/raw"), "--raw-dir", help="Folder with rates_*_M5.csv exports."
    ),
    output: Path = typer.Option(
        Path("artifacts/data_check.json"),
        "--output",
        help="Data-quality report JSON to write.",
    ),
) -> None:
    """Run CSV contract + coverage quality report -> artifacts/data_check.json (S3)."""
    import json
    import sys

    from brooks_lab.infrastructure.market_bars import CsvMarketBarsRepository

    scripts_dir = Path(__file__).resolve().parents[3] / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import market_validate as mv  # type: ignore[import-not-found]  # noqa: import_outside_top_level

    repo = CsvMarketBarsRepository(raw_dir)
    report: dict[str, Any] = {"raw_dir": str(raw_dir), "symbols": {}, "ok": True}
    for symbol in repo.symbols():
        path = raw_dir / f"rates_{symbol}_M5.csv"
        parsed = mv.parse_rates_csv(path)
        row_issues = mv.validate_rows(parsed["rows"])
        cov = repo.coverage(symbol)
        entry = {
            "n_rows": len(parsed["rows"]),
            "parse_errors": parsed["errors"],
            "row_anomalies": row_issues,
            "n_days": cov.n_days if cov else 0,
            "missing_weekdays": cov.missing_weekdays if cov else [],
            "gaps_over_3_days": cov.gaps_over_3_days if cov else [],
        }
        if parsed["errors"] or row_issues:
            report["ok"] = False
        report["symbols"][symbol] = entry
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    typer.echo(f"symbols={len(report['symbols'])} ok={report['ok']} -> {output}")


@app.command()
def evaluate(
    split: str = typer.Option(
        "dev",
        "--split",
        help="Split: 'dev' or 'test' (frozen Gold-Test; logged once per engine version).",
    ),
    config_file: Path = typer.Option(
        Path("config/default.yaml"), "--config", help="YAML with engine/eval/splits sections."
    ),
    calendar_file: Path = typer.Option(
        Path("config/calendar_us.yaml"), "--calendar", help="US session holiday calendar."
    ),
    taxonomy_file: Path = typer.Option(
        Path("config/taxonomy.yaml"), "--taxonomy", help="Frozen taxonomy YAML."
    ),
    labels_dir: Path = typer.Option(
        Path("artifacts/labels"), "--labels-dir", help="Directory with label JSON files."
    ),
    inventory: Path = typer.Option(
        Path("artifacts/date_inventory.json"),
        "--inventory",
        help="Resolved date inventory JSON.",
    ),
    gold_sample: Path = typer.Option(
        Path("artifacts/sample_gold_test.json"),
        "--gold-sample",
        help="Frozen Gold-Test sample id list.",
    ),
    title_map: Path = typer.Option(
        Path("artifacts/title_map_batch1.json"),
        "--title-map",
        help="Title-prior baseline source.",
    ),
    raw_dir: Path = typer.Option(
        Path("data/market/raw"), "--raw-dir", help="Folder with rates_*_M5.csv exports."
    ),
    migrations_file: Path = typer.Option(
        Path("config/taxonomy_migrations.yaml"),
        "--migrations-file",
        help="Legacy id migration table.",
    ),
    runs_path: Path = typer.Option(
        Path("artifacts/eval_runs.jsonl"),
        "--runs",
        help="Evaluation run log (JSONL).",
    ),
    output: Path | None = typer.Option(
        None, "--output", help="Result JSON path (default: artifacts/eval_<split>.json)."
    ),
    report_path: Path = typer.Option(
        Path("docs/EVAL_REPORT.md"), "--report", help="Auto-generated Markdown report path."
    ),
    dev_artifact: Path = typer.Option(
        Path("artifacts/eval_dev.json"),
        "--dev-artifact",
        help="Dev result JSON used as majority-class baseline source for the test split.",
    ),
    test_artifact: Path = typer.Option(
        Path("artifacts/eval_test.json"),
        "--test-artifact",
        help="Test result JSON included in the report.",
    ),
) -> None:
    """Evaluate engine v0 on the dev split or the single logged test run (S7)."""
    from brooks_lab.application.eval_report import render_eval_report, summarize_for_log
    from brooks_lab.application.evaluation import (
        EvalPaths,
        evaluate_sessions,
        load_eval_sessions,
        read_eval_artifact,
    )
    from brooks_lab.application.evaluation import (
        taxonomy_version as read_taxonomy_version,
    )
    from brooks_lab.engine import ENGINE_VERSION
    from brooks_lab.infrastructure.engine_config import load_engine_config
    from brooks_lab.infrastructure.eval_config import load_calendar, load_eval_config, load_splits
    from brooks_lab.infrastructure.eval_store import (
        append_eval_run,
        ensure_test_run_allowed,
        read_jsonl,
        write_json_artifact,
    )

    if split not in {"dev", "test"}:
        raise typer.BadParameter("split must be 'dev' or 'test'")
    if split == "test":
        # Guard BEFORE touching any Gold-Test label/bar data.
        try:
            ensure_test_run_allowed(runs_path, ENGINE_VERSION)
        except RuntimeError as exc:
            typer.echo(f"Refusing test run: {exc}")
            raise typer.Exit(code=1) from exc

    engine_config = load_engine_config(config_file)
    eval_config = load_eval_config(config_file)
    calendar = load_calendar(calendar_file)
    splits = load_splits(config_file)
    test_start_date = str(splits["test_start_date"])
    paths = EvalPaths(
        labels_dir=labels_dir,
        inventory_path=inventory,
        gold_sample_path=gold_sample,
        title_map_path=title_map,
        raw_dir=raw_dir,
        migrations_path=migrations_file,
    )
    loaded = load_eval_sessions(
        paths,
        split,
        test_start_date=test_start_date,
        calendar=calendar,
        core_event_kinds=eval_config.core_event_kinds,
    )
    majority_day_type: str | None = None
    if split == "test":
        dev_result = read_eval_artifact(dev_artifact)
        if dev_result is not None:
            events = dev_result.get("events")
            if isinstance(events, dict) and isinstance(
                events.get("baseline_majority_day_type"), str
            ):
                majority_day_type = str(events["baseline_majority_day_type"])
    result = evaluate_sessions(
        engine_config,
        eval_config,
        loaded.sessions,
        split=split,
        majority_day_type=majority_day_type,
        taxonomy_version_value=read_taxonomy_version(taxonomy_file),
    )
    date_range = loaded.date_range
    result["load"] = {
        "split": loaded.split,
        "split_rule": (
            "frozen Gold-Test sample ids (sample_gold_test.json)"
            if split == "test"
            else f"resolved covered labels dated before {test_start_date}, excluding Gold-Test ids"
        ),
        "n_split_ids": loaded.n_split_ids,
        "n_labeled_resolved": loaded.n_labeled_resolved,
        "n_gold_sample_ids": loaded.n_gold_sample_ids,
        "excluded": loaded.excluded,
        "date_range_start": date_range[0] if date_range else None,
        "date_range_end": date_range[1] if date_range else None,
        "test_start_date": test_start_date,
        "majority_day_type_source": (
            "dev artifact" if split == "test" and majority_day_type else "this split"
        ),
    }
    artifact_path = output if output is not None else Path(f"artifacts/eval_{split}.json")
    write_json_artifact(artifact_path, result)
    summary = summarize_for_log(result)
    run = append_eval_run(
        runs_path,
        split=split,
        engine_version=ENGINE_VERSION,
        config_hash=str(result["engine_config_hash"]),
        taxonomy_version=str(result["taxonomy_version"]),
        artifact_path=artifact_path.as_posix(),
        summary=summary,
    )

    dev_result = read_eval_artifact(dev_artifact)
    test_result = read_eval_artifact(test_artifact)
    test_runs = [item for item in read_jsonl(runs_path) if item.get("split") == "test"]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        render_eval_report(dev_result, test_result, runs=test_runs),
        encoding="utf-8",
        newline="\n",
    )
    typer.echo(
        f"split={split} sessions={summary.get('n_sessions')} "
        f"eod_acc={summary.get('day_type_eod_accuracy')} "
        f"event_f1={summary.get('event_f1')} -> {artifact_path}"
    )
    typer.echo(f"logged run at {run['timestamp']} -> {runs_path}")
    if split == "test":
        typer.echo("test split run consumed for engine version " + ENGINE_VERSION)


@app.command()
def tune(
    config_file: Path = typer.Option(
        Path("config/default.yaml"), "--config", help="YAML with engine/eval/splits sections."
    ),
    calendar_file: Path = typer.Option(
        Path("config/calendar_us.yaml"), "--calendar", help="US session holiday calendar."
    ),
    labels_dir: Path = typer.Option(
        Path("artifacts/labels"), "--labels-dir", help="Directory with label JSON files."
    ),
    inventory: Path = typer.Option(
        Path("artifacts/date_inventory.json"), "--inventory", help="Resolved date inventory JSON."
    ),
    gold_sample: Path = typer.Option(
        Path("artifacts/sample_gold_test.json"),
        "--gold-sample",
        help="Frozen Gold-Test sample id list (ids only, never labels/bars).",
    ),
    title_map: Path = typer.Option(
        Path("artifacts/title_map_batch1.json"), "--title-map", help="Title-prior source."
    ),
    raw_dir: Path = typer.Option(
        Path("data/market/raw"), "--raw-dir", help="Folder with rates_*_M5.csv exports."
    ),
    migrations_file: Path = typer.Option(
        Path("config/taxonomy_migrations.yaml"),
        "--migrations-file",
        help="Legacy id migration table.",
    ),
    output_dir: Path = typer.Option(
        Path("artifacts"), "--output-dir", help="Directory for tune_trials.jsonl / tune_best.json."
    ),
    max_trials: int | None = typer.Option(
        None, "--max-trials", help="Override eval.tune_max_trials (all trials are logged)."
    ),
    folds: int | None = typer.Option(
        None, "--folds", help="Override eval.tune_folds (date-blocked CV)."
    ),
) -> None:
    """Dev-only grid tuning with date-blocked CV (never reads the test split)."""
    from brooks_lab.application.evaluation import EvalPaths, load_eval_sessions
    from brooks_lab.application.tuning import run_tuning
    from brooks_lab.infrastructure.engine_config import load_engine_config
    from brooks_lab.infrastructure.eval_config import load_calendar, load_eval_config, load_splits

    engine_config = load_engine_config(config_file)
    eval_config = load_eval_config(config_file)
    calendar = load_calendar(calendar_file)
    splits = load_splits(config_file)
    paths = EvalPaths(
        labels_dir=labels_dir,
        inventory_path=inventory,
        gold_sample_path=gold_sample,
        title_map_path=title_map,
        raw_dir=raw_dir,
        migrations_path=migrations_file,
    )
    # Hard-coded dev split: the command has no --split option and never loads test.
    loaded = load_eval_sessions(
        paths,
        "dev",
        test_start_date=str(splits["test_start_date"]),
        calendar=calendar,
        core_event_kinds=eval_config.core_event_kinds,
    )
    payload = run_tuning(
        engine_config,
        eval_config,
        loaded.sessions,
        out_dir=output_dir,
        max_trials=max_trials,
        folds=folds,
    )
    best_raw = payload.get("best")
    best = best_raw if isinstance(best_raw, dict) else {}
    typer.echo(
        f"trials={payload.get('n_trials')} folds={payload.get('folds')} "
        f"best_overrides={best.get('overrides')} "
        f"cv_event_f1={best.get('cv_mean_event_f1')} "
        f"-> {output_dir / 'tune_best.json'}"
    )


def _parse_date(value: str) -> date:
    from datetime import date

    return date.fromisoformat(value)


def main() -> None:
    """Console-script entry point."""
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
