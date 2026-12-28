# Python port roadmap

Internal planning note. This file lives in `data-raw/`, which `.Rbuildignore`
excludes from the R build and pkgdown never renders. It describes how to build
a Python client with function parity to the R package at version 0.7.0. Steps 0
to 3 of the delivery plan are done.

Every contract below comes from the R sources (`R/*.R`), `NAMESPACE`,
`inst/datasets.json`, `inst/projects.json`, the test suite, and `AGENTS.md`
as of version 0.7.0 (commit `5f92a28`). Where the code and `AGENTS.md`
disagree, the code wins.

## Status on 2026-12-25

The contracts are written and the design is ready to build. Publishing has to
wait for Insper Dataverse, which has answered HTTP 503 in every check since
2026-12-19.

- 21 of the 35 active resources can be downloaded today from GitHub releases
  (10 through `release`, 11 through `backup`). They cover the default resource
  of 9 of the 23 active aliases, so most of the download code can be tested
  live before Dataverse returns.
- `itbi_sp`, `alvaras_sp`, and `geoses_sp` have no public deposit (see
  `TODO.md`) and will fail even after the server returns.
- `query_dataset()` fails in R for the 7 spatial parquet resources served from the
  backup release. DuckDB 1.5.5 and 2.0.1 both reject their GeoParquet metadata,
  which has no version field. `SET enable_geoparquet_conversion=false` makes
  them readable, with the geometry as WKB bytes.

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
- `resources.<name>.years` is a list, or a string when there is one year.
- `resources.<name>.backup` is absent or has the same shape as `release`.
  `files` is a string when the backup holds one file (`mortalidade_sp`
  `distritos`). Pass every such field through one `_as_list()` helper, since
  iterating the raw string would walk its characters.
- `resources.<name>.release` is absent or an object with `repo`, `tag`, and
  `files`. `files` lists the resource's data files plus the release's
  documentation workbook. See "Release bridge" below.

### Identifier resolution (`resolve_dataset()`)

Order matters and differs slightly from the prose in `AGENTS.md`.

1. Reject anything that is not a single non-empty string.
2. If the input starts with `http://` or `https://` (lower case only, as in R),
   or with `doi:` in any case, extract the first match of `10\.(?:60873|48808)/[A-Za-z0-9._/-]+`, then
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
- Zero rows warns "No datasets matched." and returns the empty frame.

`list_resources(dataset)`: alias only. Unregistered input raises; retired and
unpublished raise through `resolve_dataset()`. Columns are `resource`, `title`,
`is_spatial`, `years` (comma-joined, missing when empty), `formats`
(comma-joined), and `default`.

`list_projects(project)`: columns `project`, `title`, `repo_url`,
`visibility`, `n_datasets`, `datasets` (comma-joined). The filter matches
`project` or `title`, case-insensitively. Zero matches warns.

`open_project(x, open=True)`: try `x` as a project slug, then as an alias
whose `project` field names a known project. Print the title, slug, datasets,
and repository. Warn when `visibility` is `"private"`. With no `repo_url`,
say the code is not published and return `None`. Return the URL. `open=True`
always calls `webbrowser.open()`. R also requires an interactive session, which
Python cannot define reliably, so scripts pass `open=False`.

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

Format preference (`format_priority()`) in Python:

- Spatial: `gpkg`, `geojson`, `parquet`, `tab`, `csv`, `xlsx`.
- Other: `parquet`, `tab`, `csv`, `gpkg`, `geojson`, `xlsx`.

R puts `rds` ahead of `parquet`, and Python has no `rds` reader (decision 4).
`gpkg` and `geojson` leave the list when geopandas is missing. Spatial
resources then fall back to `parquet`, whose geometry column holds WKB bytes.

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

### Backups

Added in R 0.7.0 (`with_backup()` in `R/utils.R`). `get_dataset()` and
`query_dataset()` share this logic. `get_dataverse()` and `cite_dataset()` do
not use it.

1. Read from the resource's own source, which is Dataverse unless `release` is
   set.
2. On a failed request, re-raise when the resource has a `release`, when the
   response was a 404 (Python also counts a 401), or when `/api/info/version` answers 200 within 5
   seconds. A withdrawn deposit must never be served from its backup.
3. Otherwise read from `backup` through the release code path, after a warning
   saying that Dataverse is not responding. Without a `backup`, raise
   "Insper Dataverse is not responding" and name the DOI.
4. A backup may lack some formats. Intersect the resource's `formats` with the
   extensions of the backup files before checking `format`.
5. The result carries `attrs["release"]`, as for a release resource. No backup
   holds a documentation workbook today, so `docs=True` returns `docs=None`
   with a warning.

Only request failures count. Validation errors, missing extras, and parsing
errors pass through unchanged. The HTTP helper raises a private
`RequestError` carrying the status code. In `query_dataset()`, only
`duckdb.IOException` and its subclass `duckdb.HTTPException` count as request
failures, so a malformed file is never reported as an outage. A 404 is an
`HTTPException` with `status_code` 404. This differs from R on purpose, since R
treats every DuckDB error as a request failure.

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
   or `^documenta` (case-insensitive) when the pattern is null. Match on the
   listed label, as R does, so an ingested `Documentacao.tab` is ignored.
10. Check every needed reader before the first download: the data reader
    and, with `docs=True` and a workbook found, the Excel reader. A missing
    extra raises before the first file download. The file listing comes
    earlier, in step 6.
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
- A failed listing raises with the underlying message. A 401, 403, or 404 adds
  "may be restricted, unpublished, or withdrawn", which R always adds.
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
| `xlsx` | `.xlsx` only | `readxl::read_excel` (also `.xls`) | `pandas.read_excel` (openpyxl) |
| `rds` | `.rds` | `readRDS` | see decision 4 |

Any other type raises "Unsupported file type" naming the file. Delimited text
must download the original upload, because Dataverse ingests `.tab` files.
`.xls` is unsupported because openpyxl cannot read it, and no registered resource
ships one.

Pass `keep_default_na=False, na_values=["", "NA"]` to `read_csv`. The pandas
default also turns text such as `None` into a missing value, while readr treats
only empty cells and `NA` as missing.

A `.tab` label does not guarantee tab-separated text. Dataverse renames any
ingested table to `.tab`, so an uploaded workbook is listed as
`Documentacao.tab` with `originalFileName` set to the `.xlsx`. The file listing
carries `originalFileFormat` and `originalFileName` for ingested files only.
Use the presence of `originalFileName` to decide whether to send
`format=original`, and use its extension to choose the reader. Without a name, the
converted `.tab` is downloaded. This differs from R on purpose,
since R always reads a `.tab` as tab-separated.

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
  DuckDB can range-read.
- Read with `read_parquet([...], union_by_name = true)` on one cached DuckDB
  connection that runs `SET enable_geoparquet_conversion=false`. DuckDB for
  Python installs and loads `httpfs` by itself.
- Return a `duckdb.DuckDBPyRelation`. DuckDB 2.0 removed `fetchone()` from
  relations, so examples use `.df()` and `.fetchall()`.

### Citations

`cite_dataset(dataset, format="text" | "bibtex" | "ris")`:

- Accepts an alias, DOI, or URL through `resolve_dataset()`.
- Reads `metadataBlocks.citation.fields`: `title`, `author[].authorName`,
  `dsDescription[].dsDescriptionValue`. Year comes from `publicationDate`,
  then `releaseTime`, then the current year. Missing authors become
  `"Insper Cidades"`.
- Formats must match R byte for byte. BibTeX separates authors with `and`, and the
  other formats start from the names joined by `; `. The BibTeX key is the
  first author's surname (text before the first `,` or `;`) plus the year, with
  everything outside `[A-Za-z]` removed from the name. `Gonçalves` becomes
  `Gonalves`, so do not use `str.isalpha()`.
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
    _http.py           one request function and the download (urllib)
    _release.py        files served from GitHub
    _dataverse.py      file listing, metadata, download, switch to the backup
    _readers.py        type -> reader map, optional-dependency checks
    discovery.py       list_datasets(), list_resources(), list_projects(), open_project()
    download.py        get_dataset(), get_dataverse()
    query.py           query_dataset()
    cite.py            cite_dataset()
    data/              bundled datasets.json and projects.json
  tests/
```

- **HTTP.** Call the Dataverse native API with `urllib.request` rather than
  depending on `pyDataverse`. The client needs three endpoints:
  `/api/datasets/:persistentId/versions/:latest` for metadata, the same path
  plus `/files` for the listing, and `/api/access/datafile/{id}`. The first two
  take `?persistentId=doi:<doi>`. Set an explicit timeout on every request (R
  allows 600 seconds per release file) and stream downloads to a temporary file.
  Request `format=original` only for ingested tabular files, and leave
  `gbrecs` off for real downloads so they keep counting.
- **One exception class.** `InspercidadosError` for domain errors.
  `TypeError` and `ValueError` cover argument validation. Messages keep the R
  wording so users of both packages see the same text.
- **Messages.** `open_project()` prints. Backup and format fallbacks, ambiguous
  picks, and empty results use `warnings.warn`. Download progress goes through
  `logging`, which hides informational lines by default.
- **Bundled registry.** The build copies `inst/datasets.json` and
  `inst/projects.json` into `src/inspercidados/data/`. The copy is generated,
  never edited, and git ignores it. Editable installs run the same hook.

## Decisions

The maintainer confirmed items 1, 2, and 3 on 2026-12-25, because they are hard
to undo after a release. The rest are working defaults.

1. **Repository layout.** A `python/` folder in this repository, listed in
   `.Rbuildignore` as `^python$`. One repository keeps one registry and lets a
   registry PR run both test suites. A separate repository would need a sync
   job for the bundled JSON.
2. **Distribution.** The name is `inspercidados`, which was free on PyPI and
   TestPyPI on 2026-12-25. Until the PyPI release, users install with
   `pip install "inspercidados @ git+https://github.com/inspercidades/inspercidados#subdirectory=python"`.
3. **Data frame library.** pandas, because geopandas, the Excel reader, and
   DuckDB's `.df()` all speak it.
4. **RDS files.** Not supported. Every resource that ships `rds` also ships
   `parquet`, `tab`, or `csv`. `formats` still lists `rds`, because the file
   exists. `format="rds"`, or an `.rds` picked in `get_dataverse()`, raises
   "Python cannot read .rds files" and names the other formats or files.
5. **Column types.** Promise the same columns and row counts as R. `readr`
   guesses dates and pandas does not, so dtypes may differ. Text files also lose
   leading zeros in pandas (`01` becomes `1`), while readr keeps them. This
   can affect `embarques_mensais`, `linhas_motiva`, and `estacoes_motiva`,
   which have no parquet. Step 4 compares their values and sets column types
   if needed. The geometry column of a GeoPackage is `geometry` in geopandas
   and `geom` in sf. Three cases also differ from R, and no file on GitHub has
   them: repeated or empty column names get other suffixes, a numeric text
   column holding `NaN` or `Inf` stays text, and an Excel table that does not
   start in cell A1 keeps its empty rows and columns. Step 4 looks for them on
   Dataverse.
6. **`formats` and `years` columns.** Comma-joined strings, as in R.
7. **Citation output.** Return the string and print nothing.
8. **DOI on lazy relations.** Return the bare relation. R's `doi` attribute has
   no counterpart worth a wrapper class.
9. **Python floor.** 3.11.
10. **Dependencies.** Core is pandas and pyarrow. With text readers alone, 11
    of the 35 active resources would be unreadable; with parquet, none are.
    Extras are `spatial` (geopandas), `excel` (openpyxl), `query` (duckdb),
    and `all`.
11. **Build tooling.** `uv`, `hatchling`, `ruff`, `pytest`. A 15-line hatch
    build hook copies the JSON from `../inst`, or keeps the copy already inside
    the sdist. `force-include` and symlinks both failed in a trial, because
    `uv build` builds the wheel from the sdist, where `../inst` does not exist.
    The hook passed for sdist, wheel, git subdirectory, and editable installs.
12. **Versions and tags.** Python has its own version and uses `py-v0.1.0` tags.
    R keeps `v0.7.0`.

## Delivery plan

Each step is one PR with green CI. Steps 0 to 3 do not need Dataverse.
Live tests for backups pass the `backup` entry to the internal reader directly.
Through the public functions they would stop using the backup once Dataverse
returns.

### Step 0: fix `query_dataset()` in R

- Run `SET enable_geoparquet_conversion=false` in `duckdb_connection()`.
- Test with a small GeoParquet file whose metadata lacks a version.
- Add a NEWS line. Spatial parquet files that DuckDB already reads will now
  return their geometry as WKB bytes instead of a `GEOMETRY` column.

Done when `query_dataset("areas_coleta_mare")` returns `area` and `geom`. This
PR is independent of the port and ships first, as 0.7.1.

### Step 1: offline core

- `python/` scaffold, build hook, `^python$` in `.Rbuildignore`, and a CI job
  on Linux for the oldest and newest supported Python, plus one on Windows. Add
  `paths-ignore: python/**` to the R workflows.
- `_registry.py`, `_resolve.py`, `_select.py`, and `discovery.py`.
- The registry contract test, which also runs on any PR that touches `inst/`.

Done when the discovery golden files match, every case in `test-resolve.R` and
`test-select-file.R` has a Python counterpart (except those about `rds`), and the wheel holds both JSON
files.

### Step 2a: downloads from GitHub

- `_readers.py` and `get_dataset()` for `release` and `backup` resources.
- Python counterparts for `test-release.R`.

Done when a live run reads all 21 resources available from GitHub with the same
column names and row counts as R. `tests/test_live.py` runs this comparison.

### Step 2b: downloads from Dataverse

- `_dataverse.py`, `get_dataverse()`, metadata documentation, and the switch from
  Dataverse to the backup.
- Python counterparts for `test-backup.R`.

Done when the default suite passes offline against the fixtures. The real server
is checked in step 4.

### Step 3: queries and citations

- `query_dataset()` and `cite_dataset()`.

Done when `query_dataset()` returns R's row count for the 20 GitHub resources
that have parquet, and the three citation formats match R byte for byte on
the same metadata.

### Step 4: Dataverse verification and release

Starts when `/api/info/version` answers 200 again. GitHub-hosted runners get
HTTP 403 from Insper Dataverse (issue #31), so run the live checks from a machine
with access.

- Record real Insper responses and replace the `demo.dataverse.org` fixtures.
- Check that the sizes in the file listing match the downloads, since a mismatch
  raises, and look for converted files without `originalFileName`.
- Confirm `format=original`, the 404 of a withdrawn deposit, and `gbrecs=true`
  against the server.
- Sweep the default resource of every active alias in both languages. Exclude
  the aliases that `TODO.md` lists as withdrawn.
- Write the README, publish to TestPyPI and then PyPI as `0.1.0`, and tell
  `AGENTS.md` about the third copy of `registry_schema_version`.

Done when the sweep matches R and `pip install inspercidados` works in a clean
environment.

## Testing strategy

- **Golden parity files.** An R script in `python/tests/fixtures/` runs the R
  functions over a fixed argument matrix and writes JSON: `list_datasets()`
  over each filter and `include`, `list_resources()` for every active alias,
  `list_projects()`, `resolve_dataset()` successes and error classes,
  `select_dv_file()` cases with an explicit `prefer`, and the citation
  formatters, including an accented author. The script reads a small frozen
  registry kept with the fixtures, so catalog updates never change the golden
  files. Regenerate them only when R behavior changes.
- **HTTP fixtures.** Patch the single HTTP function in tests, with no network in
  the default suite. Insper responses cannot be recorded during the outage, so
  steps 2b and 3 use responses recorded from `demo.dataverse.org`, which runs the
  same software. Listings and metadata work there, but file downloads returned
  404 in a trial, so use small local files for the contents. Step 4 replaces
  them with Insper responses for `pemob_anual`, `qualidade_ar_mare`, and
  `iptu_sp`.
- **Live tests.** Mark with `@pytest.mark.live` and run only when
  `INSPERCIDADOS_LIVE=true`. Port the per-alias sweep in
  `data-raw/check_all_datasets.R` and run it by hand before each release.
- **Registry contract.** A test loads the bundled JSON and checks that every
  `file_pattern` and `documentation_pattern` compiles with Python `re` and
  that `schema_version` is within range. Run it on every PR that touches
  `inst/`, because merging such a PR publishes the registry to Python users
  at once.
- **Missing extras.** Run the core suite once without any extra installed to
  check that preference lists skip formats and errors name the extra.

## Risks

- **Shared live registry.** A registry PR that breaks Python breaks every
  installed copy immediately. The registry contract test on `inst/` changes
  mitigates this.
- **Regex dialects.** R filters use TRE for `search` and PCRE for
  `file_pattern`; Python uses `re`. All current registry patterns compile in
  `re`, but user-supplied `search` patterns may behave differently in edge
  cases. Document it rather than emulate it.
- **Unverified Dataverse calls.** Everything written against Dataverse before
  step 4 rests on the API documentation, the source of R's `dataverse`
  package, and fixtures from another server. Do not publish to PyPI before step 4.
- **Firewall.** The server or its proxy may treat Python's default user agent
  differently from R's. Send `inspercidados-python/<version>` and check it in
  step 4.
- **Type drift.** pandas and readr infer types differently; see decision 5.
- **Two clients, one maintainer.** Every R behavior change now needs a Python
  change and a regenerated golden file. Keep the Python surface no larger
  than R's.
- **Heavy spatial install.** geopandas on Windows can fail without wheels;
  keep it an extra.
- **Name availability.** The PyPI name is free today and can be taken before
  step 4.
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
3. All golden parity tests pass, and the contract test passes on the current
   registry.
4. Retired aliases raise with `superseded_by` and `reason`; secure-room and
   unpublished aliases raise; non-Insper DOIs raise; all three URL forms
   resolve.
5. The live sweep downloads the default resource of every active alias that has
   a public deposit, with the R column names and row counts.
6. `query_dataset()` works for every parquet resource with a public deposit and uses
   `gbrecs=true` on Dataverse URLs.
7. Release resources download and query without calling Dataverse. Results of
   `get_dataset()` carry the `release` attribute, and `docs=True` reads the `Dic. <stem>` sheet.
8. With Dataverse offline, resources with a `backup` download from GitHub, and
   those whose backup has parquet can be queried (all but `mortalidade_sp`
   `distritos`). The others say that Dataverse is not responding. A 404 never
   triggers the backup.
9. Citations match R byte for byte in all three formats.
10. The default test suite runs offline; `pip install inspercidados` with no
   extras imports and lists datasets.
11. A remote registry with a newer `schema_version` falls back to the bundled
    copy, and `INSPERCIDADOS_REGISTRY=bundled` skips the network.
12. `R CMD check` and pkgdown output are unchanged by the `python/` folder.
