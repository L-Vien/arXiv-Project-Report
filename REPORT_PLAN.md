# M1–M2 report writing plan

This is an internal writing plan; it is outside the Jupyter Book table of contents. The book pages contain hidden owner notes and content prompts.

## Ownership

| Milestone | Pages | Primary writer | Scope |
| --- | --- | --- | --- |
| M1 | `index`, `01_scope_and_sources`, `02_pipeline_architecture`, `07_corpus_and_validation`, `08_results`, `09_performance`, `10_discussion` | TV1 — Lan Viên | Overall pipeline, integration, corpus validation, statistics, benchmark, analysis, discussion |
| M1 | `03_entry_discovery` | TV2 — Minh Thư | `discovery.py` architecture and diagnostics |
| M1 | `04_source_downloader` | TV3 — Bảo Nhi | `downloader.py` architecture and diagnostics |
| M1 | `05_source_processing_and_metadata` | TV4 — Quốc Học | `processor.py`, `metadata.py` architecture and diagnostics |
| M1 | `06_reference_crawling` | TV5 — Bá Đạt | `reference_crawler.py` architecture and diagnostics |
| M2 | `index`, `01_scope_and_pipeline`, `06_outputs_and_validation`, `07_results`, `08_performance`, `09_discussion` | TV1 — Lan Viên | Contracts, pipeline, export, validation, statistics, benchmark, analysis, discussion |
| M2 | `02_multifile_gathering` | TV2 — Minh Thư | `compilation_path.py`, SourceBundle |
| M2 | `03_hierarchy_parser` | TV3 — Bảo Nhi | `hierarchy.py`, RawTree |
| M2 | `04_standardization_and_content_dedup` | TV4 — Quốc Học | `normalization.py`, `deduplication.py`, final element IDs |
| M2 | `05_reference_extraction_and_dedup` | TV5 — Bá Đạt | `references.py`, `citation_rewrite.py`, ReferenceBundle and citation maps |

Each module owner writes the design, real implementation choices, input/output contract, edge cases, and module-specific limitations of their page. TV1 reviews cross-module consistency and writes the full-pipeline architecture and all shared analytical sections. Module owners provide diagnostics/examples to TV1 for the results and discussion sections; they need not write those sections.

## Figures and tables to generate at build time

| Page | Required evidence | Suggested display | Data owner |
| --- | --- | --- | --- |
| M1 results | Assigned/discovered/successful/empty/failed papers and versions; denominators | Coverage table by range; stacked status chart | TV1 from pipeline statistics, with TV2–TV4 diagnostics |
| M1 results | Average source bytes before and after figure filtering | Summary table; paired size chart | TV1 from source processing statistics supplied by TV4 |
| M1 results | References per paper and reference metadata retrieval success | Summary table; distribution chart | TV1 from TV5 diagnostics |
| M1 performance | Discovery time; end-to-end and per-paper time; peak/average RAM; peak disk; final size | Benchmark table; time distribution or resource timeline | TV1 |
| M2 results | Success and version coverage for every publication | Complete per-publication table; aggregate status chart | TV1 from statistics and validation artifacts |
| M2 results | Element kinds; element and BibTeX counts before/after deduplication | Count tables; paired bar charts | TV1 from TV4/TV5 outputs and statistics |
| M2 performance | End-to-end and average per-publication time; peak RAM; final output size | Benchmark table; per-publication time distribution | TV1 |

All analytical tables and plots must be computed when Jupyter Book compiles from reproducible run artifacts or source data. Use executable notebook pages or MyST code cells, with execution enabled in `_config.yml`; do not paste screenshots or static chart images. Keep definitions, units, denominators, and the Google Colab CPU-only testbed next to the results. Do not invent values if artifacts are missing.
