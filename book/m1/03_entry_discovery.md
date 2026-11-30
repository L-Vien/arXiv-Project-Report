# Entry Discovery Module

<!-- Owner: TV2 — Minh Thư; implementation: discovery.py. -->

## Assigned ID resolution and paper metadata

Given a total of 25,000 assigned IDs, with approximately 5,000 IDs allocated to each member, the metadata discovery process must balance two primary objectives: minimizing ID resolution failures and ensuring the accuracy of retrieved paper metadata. In addition to these objectives, execution time is another important consideration, particularly when processing large ID ranges.

According to the arXiv API usage policy, legacy APIs (including OAI-PMH, RSS, and the arXiv API) must not receive more than one request every three seconds, and requests must be made through a single connection at a time. Therefore, our implementation adheres to these restrictions while adopting different metadata discovery strategies for different ID ranges to improve processing efficiency without compromising retrieval reliability.

### Input parameters

| parameter | description |
| --------- | ----------- |
| `start_month` | start month and year of the IDs range, format: YYYY-MM |
| `start_id` | start id of assigned IDs range |
| `end_month` | end month and year of the IDs range, format: YYYY-MM |
| `output_dir` | Directory used to store checkpoint files and retrieved metadata. |
| `batch_size` | Inital discorvery batch size, defaults to 100 |
| `mode` | Execution mode, supporting all and test. |

The system supports two execution modes:

**all**: Preserves existing output files and appends newly retrieved data, allowing the discovery process to continue from previous executions.

**test**: Clears previous output files when the input arguments change, ensuring that test runs are performed with a clean output state.

### Input Validation

Before initiating the metadata discovery process, the system validates the input parameters to ensure that the assigned ID range is valid and supported.

The validation process consists of the following checks:

- **Required parameters:** Ensure that start_month, start_id, end_month, and end_id are provided.

- **Month format:** Both start_month and end_month must follow the YYYY-MM format, with the month component ranging from 01 to 12.

- **Date ordering:** The starting month must not be later than the ending month.

- **Supported date range:** The assigned ID range must fall within either a single month or two consecutive months.

- **Paper ID validity:** Both start_id and end_id must be within the range of 1 to 99999, consistent with the five-digit sequence component of the default arXiv identifier format (YYMM.XXXXX).

### Generate arXiv IDs

The system generates arXiv identifiers based on the specified starting and ending months, years, and paper ID sequence numbers.

First, the input months and years are converted into sequential month indices to facilitate iteration across the assigned date range, including transitions between years. For each month, the system determines the corresponding ID sequence boundaries:

- **Starting month:** Generates IDs from start_id to 99999.

- **Ending month:** Generates IDs from 00001 to end_id.

- **Intermediate months:** Generates the full sequence from 00001 to 99999.

- **Single-month range:** Generates IDs directly from start_id to end_id.

Each identifier follows the YYMM.XXXXX format, where YY represents the last two digits of the year, MM represents the submission month, and XXXXX is a five-digit zero-padded sequence number.

### Batch Processing 

To handle large ID ranges efficiently while complying with the arXiv API rate limit, the system adopts a batch-based processing approach. Instead of submitting individual requests for every paper ID, the generated IDs are grouped into batches with an initial batch size of 100 (configurable through the batch_size parameter).

Each batch is submitted to the arXiv API to retrieve the corresponding paper metadata. The system then processes the returned records, including extracting paper information and retrieving intermediate revision metadata when applicable. Based on the retrieval results, IDs are classified into three categories:

- **Found:** IDs successfully resolved with their corresponding metadata.

- **Not Found:** IDs for which the API returns no corresponding paper record.

- **Failed:** IDs whose retrieval process encounters errors, including requests that remain unsuccessful after retry and batch subdivision.

To improve retrieval reliability, the system implements an automatic retry and batch subdivision mechanism. When a batch request fails, the system retries the request up to three times using an exponential backoff delay. If the request remains unsuccessful, the batch is recursively divided into smaller sub-batches, with a minimum batch size of 25. This mechanism helps isolate problematic requests and prevents a single failed batch from affecting the entire discovery process.

Depending on the assigned ID range, the system implements two discovery strategies:

**Case 1: Single-Month ID Range**

When the starting and ending IDs belong to the same month, the system generates the IDs sequentially from start_id to end_id. The generated IDs are then grouped into batches and processed through the ID-based discovery mechanism described above.

**Case 2: Two Consecutive-Month ID Range**

When the assigned range spans two consecutive months, the discovery process is divided into two phases:

- **First-month discovery:** Starting from start_id, the system generates and processes consecutive ID batches up to 99999. The discovery phase continues until it reaches an empty batch, indicating that no further paper records are returned for the remaining ID range. If the upper ID boundary is reached first, the phase also terminates.

- **Second-month discovery:** The system generates IDs from 00001 to end_id for the second month and processes them using the same ID-based batch discovery mechanism.

This two-phase approach allows the system to handle month transitions while preserving the boundaries of the assigned ID range.

### Checkpoint 

To prevent data loss and support execution continuity, the system maintains checkpoint information after each successfully processed batch. Retrieved metadata, failed IDs, and unresolved IDs are appended to separate JSONL files, while the discovery state is stored in a JSON checkpoint file.

The checkpoint records the current discovery phase, the last completed batch or processed ID, and cumulative retrieval statistics. When execution resumes, the system uses this information to continue from the last recorded progress rather than restarting the entire discovery process.

Additionally, the system validates the input parameters against the existing checkpoint to prevent data from different discovery configurations from being unintentionally mixed. This mechanism supports incremental execution and improves the reliability of large-scale metadata discovery.

### Discovery Outputs

The discovery pipeline generates three JSONL files containing the results of paper discovery and one JSON file for checkpoint management. All output files are stored in the specified output directory, each output file is described as below:

| File | Description |
|---|---|
| `papers.jsonl` | Stores metadata of successfully discovered papers, including their version information. |
| `discovery_not_found.jsonl` | Stores arXiv IDs for which the API returned no matching paper. |
| `discovery_failed.jsonl` | Stores arXiv IDs whose discovery requests failed, including cases where the request continued to fail after retries and batch subdivision. |
| `discovery_state.json` | Stores the input parameters, execution progress, and cumulative discovery statistics to support checkpoint recovery. |

#### Paper Metadata Schema

Each line in `papers.jsonl` represents one successfully processed paper and contains the following fields:

| Field | Data type | Description |
|---|---|---|
| `arxiv_id` | String | The base arXiv ID of the paper, without the version suffix. |
| `title` | String | The paper's title. |
| `authors` | List[String] | A list of author names associated with the paper. |
| `submission_date` | String | The paper's initial submission date, formatted as `YYYY-MM-DD`. |
| `revised_dates` | List[String] | A list of revision dates for subsequent versions, formatted as `YYYY-MM-DD`. |
| `venue` | String or null | The journal reference associated with the paper, if available. |
| `versions` | List[String] | The complete sequence of version identifiers, from `v1` to the latest version. |

The `versions` field represents the complete version history identified for a paper, while `revised_dates` stores the corresponding dates of subsequent revisions. The initial submission date is stored separately in `submission_date`. If a paper has only one version, `revised_dates` is an empty list.

For example, a paper with four versions may have the following structure:

```json
{
  "arxiv_id": "2401.12345",
  "title": "Example Paper Title",
  "authors": [
    "Author A",
    "Author B"
  ],
  "submission_date": "2024-01-10",
  "revised_dates": [
    "2024-01-15",
    "2024-02-03",
    "2024-03-12"
  ],
  "venue": null,
  "versions": [
    "v1",
    "v2",
    "v3",
    "v4"
  ]
}
```

#### Unresolved ID Schemas

The pipeline separates unresolved IDs into two categories to distinguish between IDs that do not correspond to a returned paper and IDs whose retrieval could not be completed.

Both `discovery_not_found.jsonl` and `discovery_failed.jsonl` use a minimal record structure:

| Field | Data type | Description |
|---|---|---|
| `arxiv_id` | String | The arXiv ID associated with the unresolved result. |

Example record:

```json
{
  "arxiv_id": "2401.12345"
}
```

The distinction between these files is important:

- **Not Found:** The API request completed successfully, but the requested ID was not present in the returned results.
- **Failed:** The request could not be completed successfully, even after the retry and batch-subdivision mechanisms were applied. An ID may also be marked as failed if its required intermediate revision metadata cannot be retrieved.

Keeping these categories separate makes it possible to distinguish unavailable or unmatched IDs from retrieval failures that may require further investigation or another attempt.

#### Checkpoint State Schema

The `discovery_state.json` file records the pipeline's execution state. It allows the discovery process to resume from previously completed batches rather than restarting the entire operation.

The main fields include:

| Field | Data type | Description |
|---|---|---|
| `input_params` | Object | The input configuration used for the current discovery run. |
| `current_phase` | String | The current discovery phase, such as `ID_BATCH`, `MONTH_1_DATE_STREAM`, or `MONTH_2_ID_BATCH`. |
| `month_1_t_start_str` | String or null | Stores the starting timestamp used by the month-one date-stream implementation. |
| `month_1_offset` | Integer | Tracks the progress offset for the first-month phase. |
| `id_batch_last_completed` | Integer | Index of the last completed ID batch. |
| `id_batch_last_processed_id` | String or null | The last arXiv ID processed in the most recently completed batch. |
| `total_found` | Integer | Cumulative number of successfully discovered papers. |
| `total_not_found` | Integer | Cumulative number of IDs classified as not found. |
| `total_failed` | Integer | Cumulative number of IDs classified as failed. |

The checkpoint is updated after each completed batch. Data records are appended to their corresponding JSONL files, while the state file is updated atomically to reduce the risk of leaving a partially written checkpoint.

Before resuming a run, the pipeline compares the stored input parameters with the current configuration. If the parameters do not match, the run is rejected to prevent results from different discovery configurations from being mixed in the same output directory.

## Complete version enumeration

<!-- Explain latest-version detection and construction/verification of every version ID. -->

After resolving a paper's metadata, the system performs version enumeration to identify and retrieve its complete revision history.

First, the latest version is determined from the version suffix of the paper's arXiv identifier (e.g., v1, v2, v3). If no explicit version suffix is present, the system treats the paper as version v1.

Based on the detected latest version, the system constructs the corresponding version identifiers, covering the sequence from v1 to the latest available version. The latest version's metadata is obtained from the initial discovery result, while intermediate versions (from v2 to the version immediately preceding the latest one) are retrieved through additional batch API requests.

The system then verifies the completeness of the retrieved revision metadata. For each paper, it checks whether all expected intermediate versions have been successfully retrieved. If any required revision metadata is missing or its retrieval fails, the corresponding paper is classified as failed rather than being stored as a complete record.

For successfully processed papers, the system consolidates the version history into the final metadata record, including:

- **versions:** A sequential list of all version identifiers, from v1 to the latest version.

- **revised_dates:** The update dates associated with each revision after the initial submission, including the latest version's update date.

This process ensures that each successfully stored paper record contains a complete and consistent representation of its version history.

## Errors, limits, and module handoff

<!-- Explain request pacing, missing IDs, diagnostics, and the exact handoff to the downloader. -->
### Request Pacing and API Limitations

The discovery pipeline applies request pacing to comply with the arXiv API usage policy. Requests are processed in batches, with a three-second delay between API requests. When a request fails, the pipeline applies an exponential backoff strategy, allowing up to three retries after the initial attempt.

If a batch continues to fail, it is recursively subdivided into smaller batches to isolate problematic requests. Subdivision continues until the requests succeed or the minimum batch size is reached. IDs that remain unresolved are recorded in `discovery_failed.jsonl` for further investigation.

### Missing IDs and Discovery Limitations

A key limitation occurs when the requested range spans two consecutive months across different years, particularly when the discovery process relies on a time-based search strategy.

arXiv identifiers are not guaranteed to follow a strictly chronological order of publication. Consequently, the numerical order of paper IDs does not always correspond to their actual submission timestamps.

In this case, the discovery process uses the publication time associated with the starting ID as a reference point and searches forward through the remaining time range of the first month. This approach may overlook valid papers whose IDs are numerically greater than the starting ID but whose publication timestamps are earlier than the reference timestamp.

For example, consider a starting ID 2412.05000. A paper with an ID such as 2412.06000 may have been submitted earlier than the paper associated with 2412.05000. If the search begins from the latter paper's publication timestamp, the former paper may fall outside the searched time range and therefore remain undiscovered.

This limitation means that the discovery output may not contain every valid paper within the requested ID range. Therefore, the results should be interpreted with this potential source of incompleteness in mind, especially for ranges spanning December and January.

### Diagnostics and Error Tracking

The module separates unresolved IDs into two categories:
`
discovery_not_found.jsonl`: IDs for which the API request completed successfully but no corresponding paper metadata was returned.

`discovery_failed.jsonl`: IDs that could not be processed successfully after retries and batch subdivision.

The discovery process also maintains a checkpoint file, discovery_state.json, which stores the current processing phase, the last completed batch, and cumulative discovery statistics. Together with the execution logs, these files help identify incomplete batches and diagnose failures.


### Module Handoff

The primary output of the discovery module, `papers.jsonl`, is passed to the downloader module.

Each paper record contains the paper's base arXiv ID and its complete version information. The downloader uses these fields to identify which paper versions need to be retrieved.

Thus, the discovery module is responsible for identifying papers and collecting their metadata, while the downloader handles the subsequent retrieval of paper files.