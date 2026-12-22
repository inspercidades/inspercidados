# Python port roadmap

Internal planning note. This file lives in `data-raw/`, which `.Rbuildignore`
excludes from the R build and pkgdown never renders. It describes how to build
a Python client with function parity to the R package at version 0.6.0. No
Python code exists yet.

Every contract below comes from the R sources (`R/*.R`), `NAMESPACE`,
`inst/datasets.json`, `inst/projects.json`, the test suite, and `AGENTS.md`
as of tag `v0.6.0` (commit `8b6bc56`). Where the code and `AGENTS.md`
disagree, the code wins.

## Goal and scope

The Python package reads the same registry as the R package and gives a Python
user the same discovery, download, query, and citation capabilities. It is a
consumer only. Registry generation (`data-raw/build_registry.R`, the Google
Sheet, `aliases.csv`, `resources.csv`) stays in R.

Out of scope: publishing to Dataverse, configuring another server, reading
DOIs outside `10.60873` and `10.48808`, and porting the `data-raw/` pipelines.

## Parity inventory

`NAMESPACE` exports eleven functions. The table maps each one to its Python
counterpart. Names stay identical so documentation and examples translate
line by line.

| R export | Python | Decision |
| --- | --- | --- |
| `list_datasets()` | `list_datasets()` | Port. |
| `list_resources()` | `list_resources()` | Port. Exported in R although `AGENTS.md` omits it. |
| `list_projects()` | `list_projects()` | Port. |
| `get_dataset()` | `get_dataset()` | Port, including `docs=True`. |
| `get_dataverse()` | `get_dataverse()` | Port. |
| `query_dataset()` | `query_dataset()` | Port with the DuckDB Python API. |
| `open_project()` | `open_project()` | Port. |
| `cite_dataset()` | `cite_dataset()` | Port. |
| `get_script()` | none | Do not port. See below. |
| `browse_project()` | none | Do not port. It exists only to dodge a clash with `usethis::browse_project()`. |
| `live_examples()` | none | R tooling for `@examplesIf`. A pytest marker replaces it. |

**Deprecated shims.** `get_script()` and `browse_project()` are compatibility
shims for existing R users. A new Python package has no such users, so
shipping a shim would add a deprecated function on day one. The Python README
carries one line mapping `get_script()` to `open_project()`. Revisit only if
users ask for it; adding a forwarding function later is a few lines.

## Contracts to reproduce

### Registry

- Fetch `datasets.json` and `projects.json` from
  `https://raw.githubusercontent.com/inspercidades/inspercidados/main/inst/<file>`
  with a 3-second timeout, once per process.
- Each file wraps entries as `{"schema_version": 1, "datasets": {...}}` or
  `{"schema_version": 1, "projects": {...}}`. Accept a file only when
  `schema_version` is a number no greater than the client's
  `REGISTRY_SCHEMA_VERSION` (1) and the entries field is an object.
- If either remote file fails (network, non-200, bad JSON, newer schema),
  use both bundled copies. Never mix one remote file with one bundled file.
- A missing or unreadable bundled copy is a hard error that suggests
  reinstalling.
- R uses `options(inspercidados.registry = "remote" | "bundled")` and forces
  `bundled` under `R CMD check`. Python uses the environment variable
  `INSPERCIDADOS_REGISTRY` with the same two values; invalid values raise.
  The test suite sets it to `bundled`.
- Cache per source in a module-level dict.

Registry shapes the reader must normalize (checked against the current
`inst/*.json`):

- `projects.<slug>.datasets` is a string for single-dataset projects and a
  list otherwise, because `jsonlite` auto-unboxes. Normalize to a list.
- `repo_url` and `visibility` can be `null`. `visibility` is `"public"`,
  `"private"`, or `null`.
- Retired and unpublished entries have no `resources` and no `project`.
  Retired entries also lack `title`, `access`, and `formats`, and carry
  `superseded_by` and `reason`.
- Unpublished entries have `"doi": null` and placeholder aliases such as
  `_unpublished_23`.
- `resources.<name>.documentation_pattern` is a string or `null`.
- `list_datasets()` treats a missing `status` as `"active"`.
- `resources.<name>.release` is absent or an object with `repo`, `tag`, and
  `files`. `files` lists the resource's data files plus the release's
  documentation workbook. See "Release bridge" below.

### Identifier resolution (`resolve_dataset()`)

Order matters and differs slightly from the prose in `AGENTS.md`.

1. Reject anything that is not a single non-empty string.
2. If the input starts with `http://`, `https://`, or `doi:` (any case),
   extract the first match of `10\.(?:60873|48808)/[A-Za-z0-9._/-]+`, then
   strip trailing `/`, `&`, `#`, `?`. This covers `https://doi.org/...`,
   landing pages with `?persistentId=doi:...&version=...`, and bare `doi:`.
   No match raises "Could not extract an Insper Dataverse DOI".
3. If the input starts with `10.`, accept it only with a `10.60873/` or
   `10.48808/` prefix. Any other prefix raises. The suffix is not validated.
4. Otherwise treat it as an alias. Unknown alias raises and suggests
   `list_datasets()` and a bare DOI. `retired` raises with `reason` and
   `superseded_by` when present. `unpublished` raises with the secure-room
   message.

### Discovery

`list_datasets(search, theme, region, project, spatial, include)`:

- `include` is one of `"active"` (default), `"catalogued"` (adds
  `unpublished`), `"all"` (adds `retired`). Validate like `match.arg()`.
- Columns, in order: `alias`, `title`, `description`, `theme`, `region`,
  `project`, `access`, `is_spatial`, `formats`, `keywords`, `doi`. Missing
  strings become missing values. `formats` is a comma-separated string, or
  missing when empty. `is_spatial` is `False` when absent.
- `search` is a case-insensitive regex over `alias`, `title`, `description`,
  `theme`, `region`, and `keywords`. `theme`, `region`, and `project` are
  case-insensitive regex filters on their own column. Missing values never
  match.
- `spatial=True` keeps spatial rows; `spatial=False` drops them.
- Zero rows emits "No datasets matched." and returns the empty frame.

`list_resources(dataset)`: alias only. Unregistered input raises; retired and
unpublished raise through `resolve_dataset()`. Columns are `resource`, `title`,
`is_spatial`, `years` (comma-joined, missing when empty), `formats`
(comma-joined), and `default`.

`list_projects(project)`: columns `project`, `title`, `repo_url`,
`visibility`, `n_datasets`, `datasets` (comma-joined). The filter matches
`project` or `title`, case-insensitively. Zero matches emits a message.

`open_project(x, open=True)`: try `x` as a project slug, then as an alias
whose `project` field names a known project. Print the title, slug, datasets,
and repository. Warn when `visibility` is `"private"`. With no `repo_url`,
say the code is not published and return `None`. Open the browser only when
`open` is true and the session is interactive. Return the URL.

### File selection (`select_dv_file()`)

This helper decides which file a call downloads, so port it first and test it
hardest.

1. `filename`, when given, must exist in the listing and wins outright.
2. Keep candidates whose effective extension (extension after stripping a
   trailing `.gz`) is in `rds, csv, tab, tsv, parquet, pq, gpkg, geojson,
   xlsx, xls`. None left raises.
3. Drop files starting with `documenta`, `metadados`, `readme`, or
   `metodologia` (case-insensitive). If all candidates are documentation,
   raise and suggest `filename`.
4. Apply `file_pattern` as a regex, then `year` as a fixed substring. Each
   step raises when it removes everything.
5. One candidate left: return it. Otherwise walk the preference list and take
   the first extension with hits. With several hits, `strict` mode raises and
   non-strict mode warns and takes the first.
6. No preferred extension found: strict raises, non-strict warns and takes
   the first candidate.

Format preference (`format_priority()`), with unavailable readers removed:

- Spatial: `gpkg`, `geojson`, `rds`, `parquet`, `tab`, `csv`, `xlsx`.
- Other: `rds`, `parquet`, `tab`, `csv`, `gpkg`, `geojson`, `xlsx`.

R keeps `rds`, `tab`, `csv`, and `xlsx` in the list even when their reader is
missing; only `parquet` and the spatial formats depend on installed packages.

### Release bridge

Dataverse uploads lag one to two months behind the data, so a resource can
carry a `release` field that serves its files from a GitHub release until the
deposit catches up. The first case is `mortalidade_sp`: its ten table
resources come from `inspercidades/data-releases@mortalidade-sp-2026-12-19`,
while `distritos` stays on Dataverse.

- When `release` is present, the file listing is `release.files`. Do not call
  Dataverse or the GitHub API.
- Download from
  `https://github.com/<repo>/releases/download/<tag>/<file>`, following
  redirects. A non-200 response or a network error raises "Could not
  download <file> from release <tag>" and asks the user to report it. R checks
  the `download.file()` status because some methods save an empty file
  instead of failing.
- Attach `df.attrs["release"] = "<repo>@<tag>"` next to `doi`.
- `cite_dataset()` still cites the DOI. The bridge never changes citations.
- Release asset names flatten folders with `__`
  (`mortalidade_materna__causa_obito.csv`). Nothing in the client parses this
  except the documentation sheet choice below.
- Installed 0.5.0 lists release resources but cannot download them. The
  registry `schema_version` stayed at 1 on purpose, so the Python client must
  support `release` from its first version.

### Downloads

`get_dataset(dataset, *, resource=None, year=None, format=None, docs=False)`:

1. Alias only. Anything else raises and points to `get_dataverse()`.
2. Resolve the DOI and status through `resolve_dataset()`.
3. Resolve `resource`: the only one, else the single `default: true`, else
   raise listing names. An unknown name raises.
4. `year` must be a single scalar or `None`.
5. If the resource is spatial, `format` is `None`, and the spatial reader is
   missing, warn and fall back.
6. List deposit files, or take `release.files` for a release resource. Keep
   those matching the resource's `file_pattern` (raise "deposit may have been
   restructured" if none).
7. Lower-case `format` and require it in the resource's `formats`. Filter by
   effective extension. Note that `format="xlsx"` does not match `.xls`.
8. Call `select_dv_file(strict=True)` with `prefer = [format]` or the
   priority list.
9. Find the documentation workbook: among all listed files, not only the
   resource's, keep `.xlsx`/`.xls` names matching `documentation_pattern`,
   or `^documenta` (case-insensitive) when the pattern is null.
10. Check every needed reader before the first download: the data reader
    and, with `docs=True` and a workbook found, the Excel reader. A missing
    extra raises before any network call.
11. Download and read the file (from Dataverse or the release) and attach
    the DOI (`df.attrs["doi"]`), plus `release` for a release resource.
12. With `docs=True` and a workbook, read the sheet named `Dic. <stem>`,
    where `<stem>` is the target file name without extension, `.gz`, and
    anything up to the last `__`. Fall back to the first sheet when no sheet
    has that name. Without a workbook, a release resource returns
    `docs=None` with a message, and a Dataverse resource returns metadata as
    a dict with `title`, `description`, `authors`, `doi`, `url`, and `year`.
    Return `{"data": ..., "docs": ...}`.

`get_dataverse(x, filename=None, file_pattern=None, year=None, files=False)`:

- Accepts aliases, bare DOIs, and URLs through `resolve_dataset()`.
- A failed listing raises "may be restricted, unpublished, or withdrawn" with
  the underlying message.
- `files=True` returns the list of file names without downloading.
- Treat the deposit as spatial if any file has a `gpkg` or `geojson`
  effective extension. Use non-strict selection.

### Readers

| Type | Detected from | R reader | Python reader |
| --- | --- | --- | --- |
| `csv` | `.csv` | `readr::read_delim(",")`, original file | `pandas.read_csv` |
| `tab` | `.tab`, `.tsv` | `readr::read_delim("\t")`, original file | `pandas.read_csv(sep="\t")` |
| `csv_gz`, `tab_gz` | `.csv.gz`, `.tab.gz`, `.tsv.gz` | readr on a temp file | pandas with `compression="gzip"` |
| `parquet` | `.parquet`, `.pq` | `arrow::read_parquet` | `pandas.read_parquet` (pyarrow) |
| `gpkg`, `geojson` | `.gpkg`, `.geojson`, `.json` | `sf::st_read` | `geopandas.read_file` |
| `xlsx` | `.xlsx`, `.xls` | `readxl::read_excel` | `pandas.read_excel` (openpyxl) |
| `rds` | `.rds` | `readRDS` | see decision 4 |

Any other type raises "Unsupported file type" naming the file. Delimited text
must download the original upload, because Dataverse ingests `.tab` files.

### Lazy queries

`query_dataset(dataset, *, resource=None, year=None)`:

- Alias only, same resource and `year` validation as `get_dataset()`.
- The resource must list `parquet`; otherwise raise and point to
  `get_dataset()`.
- Keep files matching the resource pattern with a `parquet`/`pq` extension,
  plus the `year` substring when given. None left raises.
- Build `https://<server>/api/access/datafile/<id>?gbrecs=true` per file.
  `gbrecs=true` keeps queries out of Dataverse download counts.
- For a release resource, filter `release.files` the same way and use the
  release download URLs. GitHub redirects each one to a signed link that
  DuckDB can range-read. Attach the `release` label as well as the DOI.
- Read with `read_parquet([...], union_by_name = true)` on one cached DuckDB
  connection that loads `httpfs`, installing it on first failure.
- Return a `duckdb.DuckDBPyRelation`.

### Citations

`cite_dataset(dataset, format="text" | "bibtex" | "ris")`:

- Accepts an alias, DOI, or URL through `resolve_dataset()`.
- Reads `metadataBlocks.citation.fields`: `title`, `author[].authorName`,
  `dsDescription[].dsDescriptionValue`. Year comes from `publicationDate`,
  then `releaseTime`, then the current year. Missing authors become
  `"Insper Cidades"`.
- Formats must match R byte for byte. The BibTeX key is the letters of the
  first author's surname (text before the first `,` or `;`) plus the year.
  RIS writes one `AU` line per author. The publisher is `Insper Dataverse`.

### Dataverse access boundary

- Server is the constant `dataverse.datascience.insper.edu.br`; no setting
  overrides it.
- No API token. Public files only. Restricted files surface as errors.
- `secure_room` and `unpublished` entries never download.
- The client never writes to Dataverse.

## Architecture

```text
python/
  pyproject.toml
  src/inspercidados/
    __init__.py        public API re-exports
    _registry.py       fetch, schema gate, fallback, normalization
    _resolve.py        resolve_dataset(), resolve_resource_name()
    _select.py         select_dv_file(), format_priority(), extensions
    _dataverse.py      file listing, metadata, download (urllib)
    _readers.py        type -> reader map, optional-dependency checks
    discovery.py       list_datasets(), list_resources(), list_projects(), open_project()
    download.py        get_dataset(), get_dataverse()
    query.py           query_dataset()
    cite.py            cite_dataset()
    data/              bundled datasets.json and projects.json
  tests/
```

- **HTTP.** Call the Dataverse native API with `urllib.request` rather than
  depending on `pyDataverse`. The client needs three endpoints: the version
  file listing, the dataset metadata, and `/api/access/datafile/{id}`.
  Request `format=original` only for ingested tabular files, and leave
  `gbrecs` off for real downloads so they keep counting.
- **One exception class.** `InspercidadosError` for domain errors.
  `TypeError` and `ValueError` cover argument validation. Messages keep the R
  wording so users of both packages see the same text.
- **Messages.** Informational lines go through `logging` under the
  `inspercidados` logger. Fallbacks and ambiguous picks use `warnings.warn`.
- **Bundled registry.** The build copies `inst/datasets.json` and
  `inst/projects.json` into `src/inspercidados/data/`. The copy is generated,
  never edited.

## Choices to resolve before Milestone 1

Each item lists the recommendation first.

1. **Repository layout.** Recommended: a `python/` folder in this repository,
   added to `.Rbuildignore` as `^python$`. One repository keeps one registry
   and lets a registry PR run both test suites. The alternative, a separate
   repository, needs a sync job for the bundled JSON.
2. **Distribution name.** Recommended: `inspercidados` on PyPI, if free.
   Check availability and reserve it on TestPyPI first.
3. **Data frame library.** Recommended: pandas, because geopandas, the Excel
   reader, and DuckDB's `.df()` all speak it. Polars would need a separate
   spatial story.
4. **RDS files.** Recommended: drop `rds` from the Python preference list and
   reject `format="rds"` with a message naming the alternatives. Every
   resource that ships `rds` also ships `parquet`, `tab`, or `csv` today.
   The alternative is an optional `pyreadr` extra, which cannot read `sf`
   objects.
5. **Column types.** Recommended: promise the same columns and row counts as
   R, not the same dtypes. `readr` guesses dates and `pandas` does not.
6. **`formats` and `years` columns.** Recommended: keep R's comma-joined
   strings so docs match. Lists are more Pythonic but break parity tests.
7. **Citation output.** Recommended: return the string and print nothing.
   R prints and returns invisibly, which Python cannot mimic without
   duplicating output in a REPL.
8. **DOI on lazy relations.** Recommended: return the bare DuckDB relation.
   R attaches a `doi` attribute; a wrapper class to carry it is not worth the
   extra API.
9. **Python floor.** Recommended: Python 3.11 or newer, since 3.10 reaches end
   of life in October 2026.
10. **Extras.** Recommended: core depends on pandas only. Extras are
    `parquet` (pyarrow), `spatial` (geopandas, pyogrio), `excel` (openpyxl),
    `query` (duckdb, pyarrow), and `all`.
11. **Build tooling.** Recommended: `uv` with `hatchling`, `ruff`, and
    `pytest`. Confirm that `hatchling` `force-include` can copy files from
    `../inst` into both wheel and sdist; otherwise copy them in a pre-build
    step.

## Milestones

Each milestone ends with a merged PR and green CI.

### M0: scaffold and decisions

- Resolve the choices above.
- Create `python/` with `pyproject.toml`, the package skeleton, the bundled
  registry copy step, ruff, pytest, and a GitHub Actions job for Python 3.11
  to 3.13 on Linux, macOS, and Windows.
- Add `^python$` to `.Rbuildignore`.

Done when `uv build` produces a wheel that contains both JSON files, and
`R CMD check` still reports no new notes.

### M1: registry and discovery

- `_registry.py`, `list_datasets()`, `list_resources()`, `list_projects()`,
  `open_project()`.

Done when every discovery golden test passes offline, and the schema gate
and remote-to-bundled fallback are covered by tests.

### M2: resolution and file selection

- `resolve_dataset()`, `resolve_resource_name()`, `select_dv_file()`,
  `format_priority()`, extension detection.

Done when every case in `tests/testthat/test-resolve.R` and
`test-select-file.R` has a Python counterpart with the same outcome.

### M3: downloads

- `_dataverse.py`, `_readers.py`, `get_dataverse()`, `get_dataset()` with
  `docs=True`.

Done when recorded-response tests pass offline, and the live sweep downloads
the default resource of every active alias with the same column names and
row count as R.

### M4: citations

Done when the three formats match R output byte for byte for recorded
metadata, including the missing-author and missing-date fallbacks.

### M5: lazy queries

Done when `query_dataset("itbi_sp")` filters and aggregates on the live
server, matches R's row count for one year, and leaves the download count
unchanged.

### M6: documentation and release

- Python README with installation, one example per function, and the
  `get_script()` mapping line.
- Release to TestPyPI, then PyPI. Version starts at `0.1.0`, independent of
  R.
- Update `AGENTS.md` so a schema bump names the third copy of
  `REGISTRY_SCHEMA_VERSION`.

## Testing strategy

- **Golden parity files.** An R script in `python/tests/fixtures/` runs the R
  functions over a fixed argument matrix and writes JSON: `list_datasets()`
  over each filter and `include`, `list_resources()` for every active alias,
  `list_projects()`, `resolve_dataset()` successes and error classes,
  `select_dv_file()` cases, and the citation formatters. Python tests load
  the JSON and compare. Regenerate whenever R behavior changes.
- **Recorded HTTP responses.** Save file listings and metadata for a few
  deposits (`pemob_anual`, `qualidade_ar_mare`, `itbi_sp`, one secure-room
  catalog entry) and one release resource (`mortalidade_sp`, a data file and
  the documentation workbook), and patch the single HTTP function in tests. No network in
  the default suite.
- **Live tests.** Mark with `@pytest.mark.live` and run only when
  `INSPERCIDADOS_LIVE=true`. Port the per-alias sweep in
  `data-raw/check_all_datasets.R` and run it nightly, not per PR.
- **Registry contract.** A test loads the bundled JSON and checks that every
  `file_pattern` and `documentation_pattern` compiles with Python `re` and
  that `schema_version` is within range. Run it on every PR that touches
  `inst/`, because merging such a PR publishes the registry to Python users
  at once.
- **Missing extras.** Run the core suite once with only pandas installed to
  check that preference lists skip formats and errors name the extra.

## Risks

- **Shared live registry.** A registry PR that breaks Python breaks every
  installed copy immediately. The registry contract test on `inst/` changes
  mitigates this.
- **Regex dialects.** R filters use TRE for `search` and PCRE for
  `file_pattern`; Python uses `re`. All current registry patterns compile in
  `re`, but user-supplied `search` patterns may behave differently in edge
  cases. Document it rather than emulate it.
- **Original-format downloads.** The exact query parameters for ingested
  `.tab` files must match what R's `dataverse` package sends. Pin this with a
  live test before M3 closes.
- **Type drift.** pandas and readr infer types differently; see decision 5.
- **Two clients, one maintainer.** Every R behavior change now needs a Python
  change and a regenerated golden file. Keep the Python surface no larger
  than R's.
- **Heavy spatial install.** geopandas on Windows can fail without wheels;
  keep it an extra.
- **Name availability.** The PyPI name may be taken; decide before M6.
- **Moving release copies.** A release asset can be removed or renamed when
  the deposit catches up. The registry then drops the `release` field, so the
  client needs no change, but a stale bundled registry can point at a missing
  asset. The error message covers this case.

## Acceptance criteria

The port is done when all of the following hold.

1. Every R export marked "Port" in the parity table exists in Python with the
   same name, arguments (keyword-only where R uses `...`), and defaults.
2. `get_script()`, `browse_project()`, and `live_examples()` are absent, and
   the README maps `get_script()` to `open_project()`.
3. All golden parity tests pass against the current registry.
4. Retired aliases raise with `superseded_by` and `reason`; secure-room and
   unpublished aliases raise; non-Insper DOIs raise; all three URL forms
   resolve.
5. The live sweep downloads every active alias's default resource with the
   R column names and row counts.
6. `query_dataset()` works for every parquet resource and uses
   `gbrecs=true` on Dataverse URLs.
7. Release resources download and query without calling Dataverse, carry the
   `release` attribute, and `docs=True` reads the `Dic. <stem>` sheet.
8. Citations match R byte for byte in all three formats.
9. The default test suite runs offline; `pip install inspercidados` with no
   extras imports and lists datasets.
10. A remote registry with a newer `schema_version` falls back to the bundled
    copy, and `INSPERCIDADOS_REGISTRY=bundled` skips the network.
11. `R CMD check` and pkgdown output are unchanged by the `python/` folder.
