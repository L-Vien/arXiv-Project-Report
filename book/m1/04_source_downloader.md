# Source Downloader Module

<!-- Owner: TV3 — Bảo Nhi; primary implementation: src/crawling/downloader.py. -->

The **Source Downloader** retrieves the source files associated with each discovered arXiv paper and its revisions. It operates between the **Discovery** stage, which supplies paper metadata and version information, and the **Source Processor**, which extracts the text-based files required by subsequent stages. The downloader is responsible for obtaining the bytes, checking their validity, managing a reusable download cache, and reporting failures. It does not parse scientific content or extract references.

## Downloading each version

Given paper metadata containing the base arXiv ID and its
revision list, `build_versioned_ids()` generates a separate
identifier for each version. For an individual version,
`download_version()` first calls `is_download_complete()` to
check whether a valid cached source file already exists.
If the cache is valid, the function returns the existing
`.source` file path without sending another HTTP request.

On a cache miss, `download_version()` constructs a
version-specific URL using `build_source_url()` and sends
an HTTP request to
`https://export.arxiv.org/src/{versioned_id}`. The response
is streamed in **64 KiB chunks** into a temporary
`.source.part` file. The downloader rejects empty responses,
checks the received byte count against `Content-Length`
when available, and validates the detected source format.
After successful validation, the temporary file is renamed
to `.source`, an integrity marker is written, and the final
file path is returned. If downloading or validation fails,
the function raises an exception for the caller to handle.

```{mermaid}
flowchart TD
    A["Paper metadata"] --> B["build_versioned_ids()"]
    B --> C["Select versioned ID"]
    C --> D{"Valid cached source?"}
    D -->|Yes| E["Return cached .source path"]
    D -->|No| F["Build version-specific URL"]
    F --> G["Stream response to .source.part"]
    G --> H{"Length and format valid?"}
    H -->|Yes| I["Save .source and .source.ok"]
    H -->|No| J["Raise exception"]
    I --> K["Return .source path"]
```

*Figure 1. Source downloading workflow. The downloader
checks the per-version cache, retrieves missing source
files, validates the downloaded content, and returns
the source file path upon successful completion.*

### Source format validation

Source responses do not always have the same file format. Rather than relying on the `.source` filename, `detect_source_format()` examines the downloaded bytes and classifies the response as GZIP, TAR, plain TeX, PDF, HTML, or unknown. `validate_source()` applies the corresponding checks:

| Detected format | Downloader behavior |
| --- | --- |
| GZIP | Reads the compressed stream to detect truncation; checks for unexpected HTML after decompression; validates TAR members when the payload is a TAR archive. |
| TAR | Opens the archive and reads its regular-file members to detect invalid or truncated content. |
| Plain TeX | Accepts the source when recognizable TeX commands are detected. |
| PDF | Accepts the response when the PDF signature is detected and logs a warning indicating that the source is non-TeX. |
| HTML or unrecognized format | Rejects the response rather than treating an error page or unrelated bytes as a source file. |

Validation concerns the **downloaded file**, not whether a paper is useful for later TeX analysis. Consequently, a valid PDF-only response is not counted as a corrupt download simply because it contains no `.tex` file.

### Version-specific requests

An arXiv paper can have several revisions. The
`build_versioned_ids()` function generates a separate
versioned identifier for each entry in the `versions`
list supplied through paper metadata. These identifiers
can then be downloaded individually using
`download_version()` or processed as a batch using
`download_many_versions()`. For example, the following
metadata produces three distinct versioned IDs:
```python
paper = {
    "arxiv_id": "2607.28694",
    "versions": ["v1", "v2", "v3"],
}
build_versioned_ids(paper)
# ["2607.28694v1", "2607.28694v2", "2607.28694v3"]
```

| Versioned ID | Request URL | Cached source filename |
| --- | --- | --- |
| `2607.28694v1` | `https://export.arxiv.org/src/2607.28694v1` | `2607.28694v1.source` |
| `2607.28694v2` | `https://export.arxiv.org/src/2607.28694v2` | `2607.28694v2.source` |
| `2607.28694v3` | `https://export.arxiv.org/src/2607.28694v3` | `2607.28694v3.source` |

`validate_versioned_id()` checks the ID format before a URL is constructed. Separate filenames and completion markers prevent one revision from overwriting another. They also make recovery **version-specific**: a missing or invalid `v2` cache entry can be downloaded again without discarding valid copies of `v1` or `v3`. This is particularly important because the manuscript and bibliography may change between revisions.

For standalone batch use, `download_many_versions()`
iterates over a list of versioned IDs and calls
`download_with_status()` for each input. Each result
contains the versioned ID, download status, file path
(if available), and error information (if any).
The function can optionally append these results to
a JSON Lines (`.jsonl`) file for tracking download
outcomes.

Within the same batch, successfully downloaded or
previously cached IDs are recorded to avoid redundant
downloads if they appear again. Failed IDs remain
eligible for another attempt.

## Retries, rate limits, and failures

Network requests may fail due to HTTP errors, timeouts,
or incomplete transfers. The `download_with_retry()` function
handles these failures by repeatedly calling `download_version()`
up to a configured maximum number of attempts. By default,
the downloader allows **4 attempts** (1 initial attempt and
3 retries). Each HTTP request uses a configurable timeout
of 60 seconds (`settings.request_timeout` in `config.py`).

The function retries HTTP **429, 500, 502, 503, and 504**,
as well as `URLError`, `TimeoutError`, and
`IncompleteDownloadError`. For ordinary retryable errors,
the downloader applies exponential backoff:

$$
t_{\mathrm{wait}}(k) = 3 \times 2^{k-1}\ \mathrm{seconds},
$$

where $k$ is the retry number (3, 6, 12 seconds, and so on).

**HTTP 429 (Too Many Requests)** requires special handling.
When the server provides a `Retry-After` header, the downloader
parses its value as either a number of seconds or an HTTP date.
It then selects a conservative cooldown using the larger of
the server-provided delay and a configured exponential fallback.
The cooldown is applied through `DEFAULT_RATE_LIMITER` to
delay subsequent requests.

The `RateLimiter` class manages request pacing using a
configurable minimum request interval and a shared cooldown
timestamp. When a positive minimum interval is configured,
the limiter can increase the request interval after cooldown
events and gradually reduce it following consecutive
successful downloads.

The default minimum request interval is **0 seconds**, meaning
that proactive request spacing is disabled unless configured
through `ARXIV_SOURCE_REQUEST_INTERVAL`. However, HTTP 429
responses can still trigger cooldown periods before
subsequent requests.

Non-retryable HTTP errors, such as 403 and 404, are propagated
without additional attempts. Invalid source formats also raise
exceptions rather than being treated as successful downloads.
If the retry limit is exhausted, `download_with_retry()`
propagates the final exception to the caller.



```{mermaid}
flowchart TD
    A["download_with_retry()"] --> B["Call download_version()"]
    B --> C{"Download result?"}
    C -->|Success| D["Return source Path"]
    C -->|HTTP 429| E["Retry-After and cooldown"]
    C -->|Other retryable error| F["Exponential backoff"]
    C -->|Non-retryable error| G["Raise exception"]
    E --> H{"Attempts remaining?"}
    F --> H
    H -->|Yes| B
    H -->|No| G
```

*Figure 2. Retry and error-handling workflow of
`download_with_retry()`. HTTP 429 responses trigger
rate-limit cooldowns, while other retryable errors
use exponential backoff. Non-retryable errors and
exhausted retry attempts propagate exceptions to
the caller.*

### Safe downloads, integrity checks, and cache reuse

The downloader does not treat a partially written file as a successful download. A new transfer clears stale `.part` content before beginning and removes the temporary file after an unsuccessful attempt. Only a file that passes the length and format checks is promoted to the final `.source` path.

`write_integrity_marker()` creates `<versioned_id>.source.ok` with the file size, modification timestamp, SHA-256 digest, completion timestamp, and a `downloaded` status. The marker is written through a temporary file and renamed to reduce the risk of partially written metadata. `verify_integrity()` can compare the source against this metadata; the full verification path recalculates SHA-256. For faster cache checks, `fast=True` may accept a matching file size and modification timestamp without recomputing the hash. Legacy markers without a checksum are not considered sufficient evidence of a completed download.

The downloader supports cache reuse through
`is_download_complete()`, which checks the downloaded source
file and its corresponding integrity marker. If the cache is
valid, `download_version()` returns the existing file path
without issuing another HTTP request.

If the cached file is missing or fails verification, the
downloader starts a new transfer. It does not resume a
partially downloaded file from the point of interruption.
The `remove_cached_source()` function is also provided
for explicit cache cleanup, removing both the source file
and its completion marker.

### PDF handling


The downloader supports PDF responses through two mechanisms.
First, when the version-specific `/src/` endpoint returns a
PDF file, `download_version()` accepts the response after
`validate_source()` identifies its PDF signature. The file
is stored as a `.source` artifact, and a warning is logged
to indicate that the downloaded content is non-TeX.

Second, the module provides `download_pdf()` to retrieve
a specific arXiv version directly from
`https://export.arxiv.org/pdf/{versioned_id}`.
The function checks for an existing valid PDF cache before
downloading. On a cache miss, it streams the response into
a temporary `.pdf.part` file, verifies transfer completeness
and the `%PDF-` signature, then finalizes the `.pdf` file
and writes an integrity marker.

The downloader itself does not automatically invoke
`download_pdf()` when `/src/` returns HTTP 404.
Instead, this function can be called by the integrated
pipeline to perform PDF fallback. Both downloading
mechanisms preserve the retrieved file without attempting
to extract TeX content.

## Download output contract

The Source Downloader produces validated download artifacts
and structured results that can be consumed by subsequent
modules. Its primary responsibility is to retrieve and
verify source files, not to extract or interpret their
scientific content.

The module provides the following outputs:

| Artifact or result | Function | Description |
| --- | --- | --- |
| `<versioned_id>.source` | `download_version()` | Downloaded source content from the version-specific `/src/` endpoint. |
| `<versioned_id>.source.ok` | `write_integrity_marker()` | Completion marker containing download status, file size, modification timestamp, SHA-256 checksum, and completion time. |
| `<versioned_id>.source.part` | `_download_file()` | Temporary file used during source downloading; it is not considered a completed artifact. |
| `<versioned_id>.pdf` | `download_pdf()` | Downloaded PDF content from the version-specific `/pdf/` endpoint. |
| `<versioned_id>.pdf.ok` | `write_integrity_marker()` | Integrity marker for a successfully downloaded PDF. |
| `<versioned_id>.pdf.part` | `_download_file()` | Temporary file used during PDF downloading. |
| `Path` | `download_version()`, `download_with_retry()`, `download_pdf()` | Path to the successfully downloaded or reused file. |
| Result dictionary | `download_with_status()` | Structured outcome containing `versioned_id`, `status`, `path`, and `error`. |
| Result list / JSONL | `download_many_versions()` | Collection of per-version download results, optionally appended to a JSON Lines file. |

### Download status reporting

The `download_with_status()` function provides three
possible download statuses:

- **`downloaded`**: The source file was successfully downloaded.
- **`skipped`**: A valid cached source file already existed.
- **`failed`**: The download operation failed, and error information was recorded.

Each result contains the following fields:

```python
{
    "versioned_id": "2607.28694v1",
    "status": "downloaded",
    "path": "<output_dir>/2607.28694v1.source",
    "error": None
}
```

For batch operations, `download_many_versions()` returns
a list of these result dictionaries and can optionally
append each result to a JSONL file.

The downloader preserves downloaded bytes and their
integrity metadata. Archive extraction, TeX file
selection, and subsequent content processing are
outside the responsibilities of this module.

### Observability and evaluation

In the integrated pipeline, source downloads are performed
through direct calls to `download_version()` and, when PDF
fallback is required, `download_pdf()`. The pipeline
coordinates retries separately and records downloader-related
metrics for performance evaluation.

The following metrics are available for the Milestone 1
experimental results:

| Metric | What it indicates |
| --- | --- |
| `source_download_time_seconds` | Accumulated time spent in version-download calls, including any retry delays within those calls. |
| `downloader_http_429_count` | Number of recorded HTTP 429 responses during source/PDF attempts. |
| `downloader_retry_count` | Number of scheduled retries. |
| `downloader_retry_sleep_seconds` | Accumulated scheduled retry delay. |
| `downloader_rate_limit_sleep_seconds` | Scheduled retry delay specifically attributed to HTTP 429. |
| `downloader_cache_hit_count` / `downloader_cache_miss_count` | Cache reuse versus attempted downloads. |
| `pdf_fallback_success_count` | Number of successful PDF fallbacks. |
| `source_time_seconds`, `completed_versions`, `failed_versions` | Source-stage duration and version-level processing outcomes. |

Because multiple source workers and other pipeline stages may overlap, these metrics should not be treated as interchangeable: **summed per-download time is not the same as overall wall-clock runtime**. Numerical results should be reported from the corresponding benchmark output, together with the worker count, request-interval configuration, cache state (cold or resumed), number of discovered papers, and total number of versions. No benchmark measurements are inferred from the implementation alone.
