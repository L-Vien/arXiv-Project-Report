# Reference Crawling Module

<!-- Owner: TV5 — Bá Đạt; implementation: reference_crawler.py, reference_enrichment.py. -->

## Role in the M1 Pipeline

The reference crawling module is responsible for enriching citing arXiv papers with bibliographic reference records indexed by Semantic Scholar. Operating as part of Milestone 1 (M1), the crawler performs a one-hop lookup: it retrieves the bibliography for each processed paper from an external graph API, but does not recursively crawl the cited papers. 

The M1 pipeline architecture cleanly separates orchestration, discovery, and downloading from reference collection. The core pipeline manages ID generation, scheduling, and overall corpus workflow, delegating reference processing to `ReferenceCrawler.process_batch`. The crawler handles HTTP communication, rate limiting, payload parsing, schema normalization, atomic file persistence, cache management, and metrics streaming. This clean boundary ensures that downstream analytics and validation stages can consume standardized reference structures without coupling to Semantic Scholar's raw API formats.

## Input Parameters and Configuration

The `ReferenceCrawler` class accepts several configuration parameters that govern its execution environment, rate pacing, retries, and batching behavior:

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `corpus_dir` | String or Path | `"data/corpus"` | Root directory where paper folders and JSON artifacts are stored. |
| `log_dir` | String or Path | `"log"` | Directory where log files, performance summaries, and metrics are written. |
| `request_delay` | Float | `1.2` | Base time interval in seconds between consecutive API requests. |
| `max_retries` | Float / Int | `5` | Maximum number of transient error retry attempts per batch. |
| `batch_size` | Integer | `100` | Number of paper IDs submitted in a single Semantic Scholar batch request (integrated M1 pipeline uses 25). |
| `api_key` | String or None | `None` | Comma-separated API keys; if omitted, keys are loaded from environment variables (`S2_API_KEY_*`, `SEMANTIC_SCHOLAR_API_KEY_*`). |
| `max_workers` | Integer or None | `None` | Maximum thread concurrency in the pool (defaults to the number of available API keys). |

## Semantic Scholar API Integration and Rate Limiting

The crawler communicates with Semantic Scholar's batch graph endpoint (`POST /graph/v1/paper/batch`). Prior to transmission, each citing arXiv ID is stripped of its version suffix and prefixed with `"ARXIV:"`. The response from the API is strictly positional: the returned list must match the length and order of the submitted IDs. The crawler validates this invariant before pairing results with input papers.

### Thread-Safe API Key Pool (`APIKeyPool`)

To maximize throughput across multiple worker threads while strictly adhering to rate limits, the module implements `APIKeyPool`. Protected by a threading lock, the pool tracks:
- Each key's next eligible request timestamp (`key_next_request`).
- Cooldown expiration deadlines (`key_cooldown_until`).
- Consecutive HTTP 429 rate limit counts (`consecutive_429`).

When a worker requests a key via `get_key_with_rate_limit`, the pool selects the key with the earliest available timestamp, enforces the configured `request_delay` (default 1.2s), and advances the key's availability timer.

### Adaptive Cooldown and Retry Policy

When an HTTP 429 (Too Many Requests) response is received, `APIKeyPool.mark_cooldown` computes an adaptive backoff delay:
1. If the server supplies a valid `Retry-After` header (parsed as seconds or HTTP datetime), that duration is used.
2. Otherwise, exponential backoff with random jitter is applied: $\min(2.0 \times 2^{\text{consecutive\_429} - 1}, 300.0) + \text{uniform}(0.1, 1.0)$.

The retry policy strictly categorizes errors into transient and permanent conditions:

| Condition | Handling Strategy |
| --- | --- |
| **HTTP 429** | Apply server or exponential cooldown, rotate API key, and retry up to a batch-level budget of $2 \times \text{number of keys}$. |
| **HTTP 5xx, Timeout, Connection Error** | Retry up to `max_retries` (default 5) using increasing backoff with jitter. |
| **Invalid JSON or Length Mismatch** | Treat as a transient malformed response; increment transient retry count and retry batch. |
| **HTTP 400, 401, 403, 404** | Treat as permanent batch error; abort transient retries immediately without wasting budget. |
| **Null Element in Response Position** | Mark the corresponding paper as `not_found`. |
| **Valid Paper with Empty References** | Mark crawl as `success` with zero references (distinguished from missing paper records). |

## Reference Normalization and Schema

The crawler normalizes each raw Semantic Scholar reference dictionary into the M1 schema. References without an arXiv identifier are fully retained with `ref_arxiv_id` set to `null`, ensuring that non-arXiv citations remain available for corpus coverage and bibliography completeness.

| Local Field | Type | Normalization Rule |
| --- | --- | --- |
| `arxiv_id` | String | Canonical arXiv ID of the citing paper (version-stripped). |
| `ref_arxiv_id` | String or null | Target arXiv ID extracted from `externalIds.ArXiv`, normalized without version suffix. |
| `ref_s2_id` | String or null | Semantic Scholar `paperId`. |
| `ref_title` | String or null | Trimmed reference title. |
| `ref_authors` | List of Strings | Filtered list of non-empty author names. |
| `ref_doi` | String or null | Normalized lowercase bare DOI extracted from `externalIds.DOI`. |
| `ref_publication_date` | String or null | Semantic Scholar publication date string. |
| `ref_publication_year` | Integer or null | Four-digit integer year parsed from Semantic Scholar year. |
| `ref_venue` | String or null | Trimmed venue or journal name. |
| `ref_submission_date` | Null | Intentionally kept `null` during crawling; populated exclusively by the enrichment pass. |

## arXiv Submission Date Enrichment (`reference_enrichment.py`)

Semantic Scholar's `publicationDate` and `year` fields represent bibliographic publication milestones rather than arXiv preprint submission dates. To maintain rigorous chronological provenance, `reference_enrichment.py` performs a separate, cacheable lookup against arXiv's metadata API for all references possessing a normalized `ref_arxiv_id`.

The enrichment process:
1. Scans all schema-v2 `references.json` files in the corpus.
2. Collects unique canonical `ref_arxiv_id` values not present in the local cache (`.arxiv_candidate_metadata_cache.json`).
3. Fetches preprint metadata in batches using the `arxiv` Python client.
4. Populates `ref_submission_date` with the initial arXiv submission date (`published`) and records `ref_submission_date_source: "arxiv"`.
5. Backfills DOI (`ref_doi`) and venue (`ref_venue`) only when those fields were absent from the Semantic Scholar record.
6. Writes updated reference documents atomically.

## Output Artifacts, Caching, and Diagnostics

For each processed citing paper, the crawler writes a schema-versioned file (`references.json`) inside the paper's corpus directory (`data/corpus/<arxiv-id>/`).

### File Schema Example

```json
{
  "schema_version": 2,
  "crawler_version": "2.0.0",
  "arxiv_id": "2401.12345",
  "status": "success",
  "retryable": false,
  "error_message": null,
  "attempt": 1,
  "timestamp": 1704067200.0,
  "references_count": 1,
  "references": [
    {
      "arxiv_id": "2401.12345",
      "ref_arxiv_id": "1706.03762",
      "ref_title": "Attention Is All You Need",
      "ref_authors": [
        "Ashish Vaswani",
        "Noam Shazeer"
      ],
      "ref_submission_date": null,
      "ref_s2_id": "204e3073870fae3d05bcbc2f6a8e263d9b72e776",
      "ref_doi": "10.5555/3295222.3295349",
      "ref_publication_date": "2017-06-12",
      "ref_publication_year": 2017,
      "ref_venue": "Advances in Neural Information Processing Systems",
      "ref_submission_date_source": "arxiv"
    }
  ]
}
```

### Caching and Atomic Persistence

- **Cache Reuse:** When `force_refresh` is false, existing `success` or `not_found` records with matching schema versions are loaded directly, bypassing API calls.
- **Cache Preservation:** If a refresh attempt encounters a transient failure (`retryable_failure` or `permanent_failure`), but a valid non-empty `success` cache already exists on disk, the existing cache is preserved, and the failure is recorded in `last_failure.json`.
- **Atomic Writes:** New or updated JSON records are written to a temporary file (`references.json.tmp`) and moved atomically via `os.replace`, preventing partial file corruption.
- **Asynchronous Metrics:** Per-paper execution metrics are queued to a background daemon thread and appended to `reference_metrics.jsonl`, while aggregate run statistics are saved to `crawler_performance_summary.jsonl` and `crawler_performance_summary.json`.

## Design Boundaries and Limitations

1. **External API Dependency:** The module is bound by Semantic Scholar's indexing coverage and API availability. Missing bibliographic fields or unindexed references cannot be recovered locally.
2. **One-Hop Scope:** The crawler does not recursively crawl target paper references.
3. **Identifier Separation:** Semantic Scholar IDs and arXiv IDs are managed independently. Citation strings that lack machine-readable external identifiers remain unlinked to arXiv records but are preserved for bibliography completeness.
