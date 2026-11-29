"""Extract the requirements of two revisions of a document and compare them.

Both PDFs are indexed and extracted from scratch in a separate data directory and Qdrant
collection, exactly as uploads are, then compared without carrying review decisions.
Needs Qdrant and Ollama. Writes a Markdown summary and the full comparison as JSON.

Usage:
    python -m eval.fetch_samples
    python -m eval.run_compare --old samples/tmp117_revB.pdf --new samples/tmp117_revC.pdf
"""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from app import compare, documents, requirements
from app.config import Settings
from app.db import DocumentStatus
from app.services import Services, build_services

EVAL_DIR = Path(__file__).parent
WORK_DIR = EVAL_DIR / ".work" / "compare"
RESULTS_DIR = EVAL_DIR / "results"
EXAMPLES = 8


def extract(services: Services, drawer_id: int, pdf: Path) -> int:
    doc_id = documents.store_upload(services, drawer_id, pdf.name, pdf.read_bytes())
    documents.ingest_document(services, doc_id)
    if documents.get_document(services, doc_id).status != DocumentStatus.READY:
        raise SystemExit(f"Ingestion of {pdf} failed.")
    requirements.start_extraction(services, doc_id)
    requirements.run_extraction(services, doc_id)
    table = requirements.get_requirements(services, doc_id)
    if table.status != "done":
        raise SystemExit(f"Extraction of {pdf} failed: {table.error}")
    print(f"{pdf.name}: {len(table.requirements)} rows", flush=True)
    return doc_id


def report(result: compare.CompareResponse, seconds: float) -> str:
    lines = [
        f"## {result.old_filename} → {result.new_filename}",
        "",
        "| Unchanged | Changed | Added | Removed |",
        "|---|---|---|---|",
        "| {unchanged} | {changed} | {added} | {removed} |".format(**result.counts),
        "",
        f"Extraction and comparison took {seconds:.0f} s.",
        "",
        "### Changed rows",
        "",
    ]
    for row in result.rows:
        if row.cls == "changed" and row.old and row.new:
            values = "; ".join(f"{v.old or '-'} → {v.new or '-'}" for v in row.values)
            lines.append(
                f"- {row.old.code} (p. {row.old.page}) → {row.new.code} (p. {row.new.page}), "
                f"{', '.join(row.changes)}{': ' + values if values else ''}"
            )
    for cls in ("added", "removed"):
        lines += ["", f"### {cls.capitalize()} rows", ""]
        for row in result.rows:
            side = row.new if cls == "added" else row.old
            if row.cls == cls and side:
                related = f" (closest: {row.related_code})" if row.related_code else ""
                lines.append(f"- {side.code} (p. {side.page}){related}: {side.quote[:90]}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--old", type=Path, required=True)
    parser.add_argument("--new", type=Path, required=True)
    args = parser.parse_args(argv)
    for pdf in (args.old, args.new):
        if not pdf.exists():
            print(f"{pdf} not found. Fetch it with: python -m eval.fetch_samples")
            return 1
    # Each pair gets its own data directory and collection, so the API can be pointed at a
    # finished comparison (DATA_DIR and QDRANT_COLLECTION) to look at it in the UI.
    pair = f"{args.old.stem}_{args.new.stem}"
    work = WORK_DIR / pair
    shutil.rmtree(work, ignore_errors=True)
    services = build_services(
        Settings(data_dir=work, qdrant_collection=f"reqtrace_compare_{pair}".lower())
    )
    services.store.drop_collection()
    documents.warm_up(services)
    drawer = documents.create_drawer(services, "comparison", is_temporary=False)
    started = time.monotonic()
    old_id = extract(services, drawer.id, args.old)
    new_id = extract(services, drawer.id, args.new)
    result = compare.to_response(compare.compare_documents(services, old_id, new_id, False))
    text = report(result, time.monotonic() - started)
    stem = f"compare_{pair}"
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"{stem}.md").write_text(text, encoding="utf-8")
    (RESULTS_DIR / f"{stem}.json").write_text(
        json.dumps(result.model_dump(by_alias=True), indent=1, ensure_ascii=False),
        encoding="utf-8",
    )
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
