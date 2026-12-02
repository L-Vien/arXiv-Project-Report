"""Export compact, reproducible M1 report data from the five final run logs."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_latest_records(path: Path) -> dict[str, dict]:
    records: dict[str, dict] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            item = json.loads(line)
            arxiv_id = item["arxiv_id"]
            records.setdefault(arxiv_id, {}).update(item)
    return records


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs-root", required=True, type=Path)
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    args = parser.parse_args()
    output_root = args.output_root
    output_root.mkdir(parents=True, exist_ok=True)
    run_rows: list[dict] = []
    paper_rows: list[dict] = []
    version_rows: list[dict] = []
    provenance: dict = {"source": "Official M1 run logs and corresponding corpus", "ranges": {}}
    for range_id in (f"range-{number:02d}" for number in range(1, 6)):
        run_dir = args.outputs_root / range_id
        corpus_dir = args.corpus_root / range_id
        input_data = read_json(run_dir / "input.json")
        summary = read_json(run_dir / "summary.json")
        state = read_json(run_dir / "run_state.json")
        discovery = read_latest_records(run_dir / "discovery.jsonl")
        manifest = read_latest_records(run_dir / "manifest.jsonl")
        found = {key for key, item in discovery.items() if item.get("status") == "found"}
        if found != set(manifest):
            raise ValueError(f"Discovery/manifest IDs differ: {range_id}")
        if summary["found_count"] != len(found):
            raise ValueError(f"Summary found count differs: {range_id}")
        corpus_dirs = {path.name for path in corpus_dir.iterdir() if path.is_dir()}
        if len(corpus_dirs) != len(found):
            raise ValueError(f"Corpus publication count differs: {range_id}")
        run_row = {
            "range_id": range_id,
            "run_id": summary["run_id"],
            "status": summary["status"],
            "created_at_utc": state["created_at_utc"],
            "updated_at_utc": state["updated_at_utc"],
            "input_fingerprint": input_data["input_fingerprint"],
            "candidate_ids": input_data["candidate_count"],
            "found_papers": summary["found_count"],
            "expected_versions": summary["total_versions"],
            "wall_seconds": summary["wall_time_seconds"],
            "discovery_seconds": summary["discovery_time_seconds"],
            "source_stage_seconds": summary["source_stage_wall_seconds"],
            "reference_stage_seconds": summary["reference_stage_wall_seconds"],
            "peak_rss_mb": summary["peak_rss_mb"],
            "average_rss_mb": summary["average_rss_mb"],
            "disk_growth_bytes": summary["disk_growth_bytes"],
            "disk_peak_used_bytes": summary["disk_peak_used_bytes"],
            "final_corpus_bytes": summary["final_corpus_size_bytes"],
            "final_run_output_bytes": summary["final_output_size_bytes"],
            "source_workers": summary["source_worker_count"],
            "source_request_interval_seconds": summary["source_request_interval_seconds"],
            "downloader_http_429_count": summary.get("downloader_http_429_count", 0),
            "reference_http_429_count": summary.get("reference_http_429_count", 0),
            "downloader_retry_count": summary.get("downloader_retry_count", 0),
            "source_cache_hit_count": summary.get("downloader_cache_hit_count", 0),
            "reference_first_utc": "",
            "reference_last_utc": "",
            "reference_enriched_papers": 0,
        }
        run_rows.append(run_row)
        provenance["ranges"][range_id] = {
            "run_id": summary["run_id"],
            "input_fingerprint": input_data["input_fingerprint"],
            "sha256": {name: sha256(run_dir / name) for name in (
                "input.json", "summary.json", "run_state.json", "discovery.jsonl", "manifest.jsonl"
            )},
        }
        range_versions = 0
        reference_timestamps: list[float] = []
        for arxiv_id in sorted(found):
            item = manifest[arxiv_id]
            paper_dir = corpus_dir / arxiv_id.replace(".", "-").replace("/", "_")
            metadata = read_json(paper_dir / "metadata.json")
            references = read_json(paper_dir / "references.json")
            reference_timestamps.append(float(references["timestamp"]))
            run_row["reference_enriched_papers"] += bool(references.get("arxiv_enrichment"))
            if metadata["arxiv_id"] != arxiv_id or references["arxiv_id"] != arxiv_id:
                raise ValueError(f"Corpus ID differs: {range_id}/{arxiv_id}")
            ref_entries = references.get("references", [])
            if len(ref_entries) != references.get("references_count"):
                raise ValueError(f"Reference count differs: {range_id}/{arxiv_id}")
            ref_result = item.get("reference", {})
            if ref_result.get("status") != references.get("status"):
                raise ValueError(f"Reference status differs: {range_id}/{arxiv_id}")
            if ref_result.get("references_count", 0) != len(ref_entries):
                raise ValueError(f"Manifest reference count differs: {range_id}/{arxiv_id}")
            version_items = item.get("source", {}).get("versions", [])
            discovery_versions = discovery[arxiv_id]["metadata"]["versions"]
            if len(version_items) != len(discovery_versions):
                raise ValueError(f"Manifest version count differs: {range_id}/{arxiv_id}")
            if len(metadata.get("revised_dates", [])) + 1 != len(discovery_versions):
                raise ValueError(f"Metadata version count differs: {range_id}/{arxiv_id}")
            status_counts: Counter[str] = Counter()
            raw_ok = 0
            kept_ok = 0
            for v in version_items:
                versioned_id = v["versioned_id"]
                version = versioned_id[len(arxiv_id):]
                status_file = paper_dir / version / "source_status.json"
                corpus_status = read_json(status_file)
                processing = v.get("processing", {})
                download = v.get("download", {})
                status = corpus_status["status"]
                if status != processing.get("status") and not (
                    status == "missing" and processing.get("status") == "not_started"
                ):
                    raise ValueError(f"Version status differs: {range_id}/{versioned_id}")
                status_counts[status] += 1
                if status == "ok":
                    raw_ok += int(corpus_status.get("raw_size", 0))
                    kept_ok += int(corpus_status.get("kept_size", 0))
                kept_files = corpus_status.get("kept_files", [])
                actual_size = 0
                missing_kept_files = 0
                if status in {"ok", "no_tex"}:
                    for relative in kept_files:
                        file_path = paper_dir / version / relative
                        if not file_path.is_file():
                            missing_kept_files += 1
                            continue
                        actual_size += file_path.stat().st_size
                version_rows.append({
                    "range_id": range_id,
                    "arxiv_id": arxiv_id,
                    "versioned_id": versioned_id,
                    "status": status,
                    "manifest_processing_status": processing.get("status"),
                    "download_status": download.get("status"),
                    "source_type": corpus_status.get("source_type"),
                    "raw_bytes": corpus_status.get("raw_size", 0),
                    "kept_bytes": corpus_status.get("kept_size", 0),
                    "actual_kept_bytes": actual_size,
                    "missing_kept_files": missing_kept_files,
                    "download_error_type": download.get("error_type", ""),
                    "download_seconds": v.get("timings", {}).get("download_seconds", 0),
                    "processing_seconds": v.get("timings", {}).get("processing_seconds", 0),
                })
            range_versions += len(version_items)
            paper_rows.append({
                "range_id": range_id,
                "arxiv_id": arxiv_id,
                "source_status": item.get("source", {}).get("status"),
                "metadata_status": item.get("metadata", {}).get("status"),
                "reference_status": references.get("status"),
                "versions": len(version_items),
                "ok_versions": status_counts["ok"],
                "no_tex_versions": status_counts["no_tex"],
                "missing_versions": status_counts["missing"],
                "extract_error_versions": status_counts["extract_error"],
                "references_count": len(ref_entries),
                "references_with_arxiv_id": sum(bool(ref.get("ref_arxiv_id")) for ref in ref_entries),
                "references_with_submission_date": sum(bool(ref.get("ref_arxiv_id")) and bool(ref.get("ref_submission_date")) for ref in ref_entries),
                "source_seconds": item.get("timings", {}).get("source_seconds", 0),
                "raw_bytes_ok": raw_ok,
                "kept_bytes_ok": kept_ok,
            })
        if range_versions != summary["total_versions"]:
            raise ValueError(f"Summary version count differs: {range_id}")
        if len(reference_timestamps) != len(found):
            raise ValueError(f"Reference timestamp count differs: {range_id}")
        run_row["reference_first_utc"] = datetime.fromtimestamp(
            min(reference_timestamps), timezone.utc
        ).isoformat()
        run_row["reference_last_utc"] = datetime.fromtimestamp(
            max(reference_timestamps), timezone.utc
        ).isoformat()
    write_csv(output_root / "runs.csv.gz", list(run_rows[0]), run_rows)
    write_csv(output_root / "papers.csv.gz", list(paper_rows[0]), paper_rows)
    write_csv(output_root / "versions.csv.gz", list(version_rows[0]), version_rows)
    (output_root / "provenance.json").write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"Exported {len(run_rows)} runs, {len(paper_rows)} papers, {len(version_rows)} versions")


if __name__ == "__main__":
    main()
