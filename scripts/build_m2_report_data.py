"""Build compact M2 report inputs from the five completed parser ranges."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

KIND_PATTERN = re.compile(rb'"kind"\s*:\s*"([^"\\]+)"')
STATUS_KEYS = ('ok', 'bibtex_partial', 'partial_parse', 'empty_no_tex', 'root_not_found', 'missing_include', 'parse_error', 'error')


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        raise ValueError(f'no rows for {path}')
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'wt', newline='', encoding='utf-8') as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def count_lines(path: Path) -> int:
    with path.open('rb') as stream:
        return sum(block.count(b'\n') for block in iter(lambda: stream.read(4 * 1024 * 1024), b''))


def scan_kinds(path: Path) -> tuple[Counter[str], str]:
    kinds: Counter[str] = Counter()
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for line in stream:
            digest.update(line)
            match = KIND_PATTERN.search(line)
            if match is None:
                raise ValueError(f'kind missing in {path}')
            kinds[match.group(1).decode('utf-8')] += 1
    return kinds, digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--outputs-root', type=Path, required=True)
    parser.add_argument('--output-root', type=Path, required=True)
    args = parser.parse_args()
    root = args.outputs_root
    target = args.output_root
    target.mkdir(parents=True, exist_ok=True)
    ranges = sorted(root.glob('range-*'))
    if len(ranges) != 5:
        raise ValueError(f'expected five ranges; found {len(ranges)}')

    runs: list[dict[str, object]] = []
    publications: list[dict[str, object]] = []
    versions: list[dict[str, object]] = []
    kinds_rows: list[dict[str, object]] = []
    diagnostics_rows: list[dict[str, object]] = []
    provenance: dict[str, object] = {'source_root': root.name, 'ranges': {}}

    for directory in ranges:
        name = directory.name
        stats = json.loads((directory / 'statistics.json').read_text())
        benchmark = json.loads((directory / 'benchmark.json').read_text())
        validation = json.loads((directory / 'validation_report.json').read_text())
        manifests = [json.loads(line) for line in (directory / 'version_manifest.jsonl').open()]
        kind_counts, elements_hash = scan_kinds(directory / 'elements.jsonl')
        hierarchy_edges = count_lines(directory / 'hierarchy.jsonl')
        bibtex_rows = count_lines(directory / 'bibtex.jsonl')
        warning_counts = Counter(item['code'] for item in validation['warnings'])
        status_counts = Counter(item['status'] for item in manifests)
        pub_ids = {item['arxiv_id'] for item in stats['per_publication']}
        if len(pub_ids) != 5000 or pub_ids != {item['arxiv_id'] for item in manifests}:
            raise ValueError(f'publication IDs mismatch in {name}')
        if len(manifests) != stats['versions']['expected']:
            raise ValueError(f'version count mismatch in {name}')
        if dict(status_counts) != {key: value for key, value in stats['versions']['status_counts'].items() if value}:
            raise ValueError(f'version status mismatch in {name}')
        if sum(kind_counts.values()) != stats['elements']['after_dedup']:
            raise ValueError(f'element count mismatch in {name}')
        if hierarchy_edges != stats['elements']['before_dedup'] - stats['versions']['parsed']:
            raise ValueError(f'hierarchy edge count mismatch in {name}')
        if bibtex_rows != stats['references']['entries_after_dedup']:
            raise ValueError(f'BibTeX row count mismatch in {name}')
        if benchmark['output']['element_count'] != stats['elements']['after_dedup']:
            raise ValueError(f'benchmark element count mismatch in {name}')
        if benchmark['output']['version_count'] != len(manifests):
            raise ValueError(f'benchmark version count mismatch in {name}')
        if validation['status'] != 'passed' or validation['errors']:
            raise ValueError(f'validation failed in {name}')
        if len(validation['warnings']) != stats['diagnostics']['warnings']:
            raise ValueError(f'warning count mismatch in {name}')

        run = {
            'range_id': name,
            'publications': stats['publications']['total'],
            'successful_publications': stats['publications']['successful'],
            'partial_publications': stats['publications']['partial'],
            'failed_publications': stats['publications']['failed'],
            'empty_publications': stats['publications']['empty'],
            'expected_versions': stats['versions']['expected'],
            'processed_versions': stats['versions']['processed'],
            'parsed_versions': stats['versions']['parsed'],
            'non_empty_tex_versions': stats['versions']['non_empty_tex'],
            'empty_versions': stats['versions']['without_tex'],
            'elements_before': stats['elements']['before_dedup'],
            'elements_after': stats['elements']['after_dedup'],
            'hierarchy_edges': hierarchy_edges,
            'references_before': stats['references']['entries_before_dedup'],
            'references_after': stats['references']['entries_after_dedup'],
            'warning_count': len(validation['warnings']),
            'wall_seconds': benchmark['wall_time_seconds'],
            'mean_publication_seconds': benchmark['average_publication_time_seconds'],
            'peak_rss_bytes': benchmark['memory']['peak_rss_bytes'],
            'output_bytes': benchmark['output']['size_bytes'],
            'workers': benchmark['execution']['workers'],
            'batch_size': benchmark['execution']['batch_size'],
            'python_version': benchmark['environment']['python_version'],
            'cpu_count': benchmark['environment']['cpu_count'],
        }
        for stage, seconds in benchmark['stage_timings_seconds'].items():
            run[f'{stage}_seconds'] = seconds
        for status in STATUS_KEYS:
            run[f'versions_{status}'] = status_counts[status]
        runs.append(run)

        for item in stats['per_publication']:
            publications.append({
                'range_id': name, 'arxiv_id': item['arxiv_id'],
                'status': item['status'],
                'expected_versions': item['versions']['expected'],
                'processed_versions': item['versions']['processed'],
                'parsed_versions': item['versions']['parsed'],
                'empty_versions': item['versions']['empty_no_tex'],
                'failed_versions': item['versions']['failed'],
                'elements_before': item['elements']['before_dedup'],
                'elements_after': item['elements']['after_dedup'],
                'references_before': item['references']['entries_before_dedup'],
                'references_after': item['references']['entries_after_dedup'],
                'elapsed_seconds': benchmark['publication_times_seconds'][item['arxiv_id']],
                'warning_count': item['validation']['warnings'],
            })
        for item in manifests:
            versions.append({'range_id': name, **item})
        for kind, count in sorted(kind_counts.items()):
            kinds_rows.append({'range_id': name, 'kind': kind, 'count': count})
        for code, count in sorted(warning_counts.items()):
            diagnostics_rows.append({'range_id': name, 'code': code, 'count': count})
        provenance['ranges'][name] = {
            'statistics_sha256': file_hash(directory / 'statistics.json'),
            'benchmark_sha256': file_hash(directory / 'benchmark.json'),
            'validation_report_sha256': file_hash(directory / 'validation_report.json'),
            'version_manifest_sha256': file_hash(directory / 'version_manifest.jsonl'),
            'elements_sha256': elements_hash,
        }
        print(name, 'publications', len(pub_ids), 'versions', len(manifests), 'elements', sum(kind_counts.values()))

    write_csv(target / 'runs.csv.gz', runs)
    write_csv(target / 'publications.csv.gz', publications)
    write_csv(target / 'versions.csv.gz', versions)
    write_csv(target / 'element_kinds.csv', kinds_rows)
    write_csv(target / 'diagnostics.csv', diagnostics_rows)
    (target / 'provenance.json').write_text(json.dumps(provenance, indent=2) + '\n')


if __name__ == '__main__':
    main()
