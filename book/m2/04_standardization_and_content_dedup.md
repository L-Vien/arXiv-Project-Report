# Standardization and Full-Text Deduplication Module

<!-- Owner: TV4 — Quốc Học; implementation: normalization.py and deduplication.py. Receives citation maps from TV5. -->

## LaTeX cleanup and math normalization

<!-- Remove nonsemantic formatting; normalize whitespace, inline math, and block math. Show generated before/after examples. -->

## Sentence leaves and final element kinds

<!-- Split prose into sentences while protecting commands, math, citations, URLs, decimals, and abbreviations. Convert table/figure content; do not retain paragraph as a final leaf. -->

## Citation-key rewrite and cross-version content deduplication

<!-- Apply TV5's citation maps during normalization. Deduplicate exact cleaned content within each publication, preserve kind, produce deterministic element IDs and version-specific hierarchy mapping. -->
