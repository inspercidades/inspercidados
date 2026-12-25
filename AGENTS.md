# AGENTS.md

This file provides guidance to Codex when working with this repository.

## Project Overview

**inspercidados** is an R package that provides simple, reproducible access to curated Brazilian urban research datasets hosted on Insper's Dataverse. It is aimed at researchers who want clean data in R with minimal friction.

The package is a thin wrapper around the `dataverse` R package. Insper's Dataverse is the single source of truth for data and metadata — the package does not duplicate metadata locally.

**Scope.** The package serves a curated, hand-selected subset of Insper Cidades datasets. It is not an API client for every deposit on Insper's Dataverse and not for every Insper Cidades study. Deposits outside the curated catalog stay out of the registry on purpose, even when they share the same server.

The package website is built with **pkgdown**.

## Core Functions (Public API)

| Function           | Purpose                                                                                                                                                    |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `list_datasets()`  | List datasets; `search`, `theme`, `region`, `project`, and `spatial` filters; `include` switches between active, catalogued (secure room), and all entries |
| `list_projects()`  | List the studies behind the datasets, with their repos                                                                                                     |
| `get_dataset()`    | Download a registered dataset into R                                                                                                                       |
| `query_dataset()`  | Query a registered parquet dataset lazily with DuckDB, without downloading it |
| `get_dataverse()`  | Download any Insper Dataverse deposit from a pasted DOI/URL                                                                                                |
| `open_project()` | Print a study, its datasets, and open its repository                                                                                                       |
| `cite_dataset()`   | Generate a citation for a dataset                                                                                                                          |
| `get_script()`     | Deprecated shim (lifecycle badge + `cli_warn`) that forwards to `open_project()`                                                                         |

## Package Architecture

```
inst/datasets.json          <- alias -> DOI, metadata, logical resources, status
inst/projects.json          <- project slug -> title, repo_url, visibility, member datasets
inst/scripts/               <- standalone pipeline scripts shipped with the package
data-raw/build_registry.R   <- Google Sheet + Dataverse API -> both JSON files
data-raw/aliases.csv        <- DOI -> alias, project
data-raw/resources.csv      <- alias -> resource, file pattern, title, default, release tag
data-raw/projects.csv       <- project -> repo URL, visibility
data-raw/retired.csv        <- aliases that no longer resolve
data-raw/TODO.md            <- deposit and catalog backlog awaiting others
data-raw/dataverse_monitor.R <- daily Dataverse check on a Mac (launchd): status, downloads, report
python/                     <- Python client; reads the same registry (see data-raw/python-port-roadmap.md)
data-raw/_template/         <- skeleton pipeline (download -> clean -> validate -> export) for new datasets
data-raw/simu-pemob/        <- in-progress PEMOB simulation pipeline
R/list_datasets.R           <- list_datasets()
R/list_projects.R           <- list_projects()
R/get_dataset.R             <- get_dataset()
R/get_dataverse.R           <- get_dataverse()
R/query_dataset.R           <- query_dataset()
R/open_project.R          <- open_project()
R/cite_dataset.R            <- cite_dataset()
R/get_script.R              <- deprecated shim
R/utils.R                   <- internal helpers (server, resolve ID, readers)
R/live_examples.R           <- gates network-dependent examples (@examplesIf)
```

**Registry generation.** The Google Sheet "Site Cidados" / "Catálogo de dados"
is the source of truth for dataset metadata. `data-raw/build_registry.R` reads
it with `googlesheets4`, joins the alias and project tables from `data-raw/`,
queries the Dataverse API for each deposit's file list, and writes both JSON
files. When the sheet carries an `alias` column, it supplies the primary alias
for each catalog row, overriding `aliases.csv`; `aliases.csv` still provides
sub-aliases, because one deposit can hold several datasets and a single sheet
column cannot say that. `is_spatial` and `formats` are derived from the
deposited file extensions, never from the sheet's `is_geoportal` column, which
means something else. Auth uses `CIDADOS_GS4_EMAIL` from `.Renviron`.

**Titles differ between the portal and Dataverse.** `titulo_da_base_de_dados`
becomes the registry `title` that the Cidados portal and `list_datasets()` show
to a reader who has already picked the dataset, so it can stay short. A
Dataverse title is stricter and should always name what, when, and where, but
the package never reads it from the sheet. The sheet carries a separate
`titulo_dataverse` column so curators keep the deposit title in one place. A
registry title that differs from the deposit title is expected, not an error.

**An alias contains one or more logical resources.** Each resource identifies
one logical dataset through a file pattern and may be distributed in several
formats or split by a declared dimension such as year. Several aliases can
still share one deposit: `pemob_anual` and `pemob_harmonizada` both point at
`10.60873/FK2/5XUNNW`, while their resource patterns keep their files separate.

**Entries carry a `status`.** `active` is downloadable. `unpublished` is a
catalogued study with no DOI (`"doi": null`) and covers two cases that never
turn into a download: a dataset held in Insper's secure data room
(`access = "secure_room"`) and a study that is catalogued but not released
(`access = "unpublished"`). Secure-room datasets never receive a DOI, so
`unpublished` is not a promise of a future deposit. Both are discoverable via
`list_datasets(include = "catalogued")` and neither can be downloaded.
`retired` is a tombstone for an alias whose deposit was withdrawn or merged,
carrying `superseded_by` and `reason` so the error names the replacement. A
discontinued study is deleted from the sheet instead of tombstoned.
`list_datasets()` shows only `active` by default, and catalog rows without a
DOI are keyed by a `_unpublished_<row>` placeholder alias.

**`access` is separate from `status`.** It tells the user how the data can be
reached: `download` (DOI present), `secure_room` (held in Insper's secure data
room), or `unpublished` (catalogued, not yet released). It is derived from the
sheet's access column and from DOI presence, never from `is_geoportal`. The
sheet stores the access value as "Disponível para download" or
"Sala segura do Insper". A `secure_room` entry is catalog-only and will never
be downloadable.

**"Arquivado" is internal.** The sheet's access column also accepts
"Arquivado" for rows kept as a record: an older deposit replaced by a newer one,
or a withdrawn study. The validator accepts these rows, lets their link point
outside the served DOI prefixes, and ignores them when checking for shared DOIs.
`prepare_catalog()` then drops them, so they never reach the registry. Two
active rows sharing a DOI abort the build.

**The registry updates without a release.** `read_registry()` and
`read_projects()` fetch both files from `inst/` on GitHub `main` once per
session and fall back to the copies shipped with the package. Merging a
registry PR therefore publishes it to every installed version. Both files
wrap their entries as `{"schema_version": 1, "datasets": {...}}` (and
`"projects"`). An installed version ignores a remote file whose
`schema_version` is newer than `registry_schema_version` in `R/utils.R`, so
bump it (and the copies in `build_registry.R` and
`python/src/inspercidados/_registry.py`) only when older code would
misread an entry. Additive fields need no bump. `R CMD check` and the test
suite always use the shipped copy; `options(inspercidados.registry =
"bundled")` does the same for users.

**The release bridge serves resources Dataverse does not have yet.** Dataverse
uploads lag one to two months behind the data. A resource whose `release_tag`
column in `data-raw/resources.csv` is filled is built from that GitHub release
of `inspercidades/data-releases` instead of the deposit. `build_registry.R`
lists the release assets through the GitHub API, matches the resource pattern
against them, and writes a `release` field (`repo`, `tag`, and `files`, which
holds the resource's data files plus the release's documentation workbook).
`get_dataset()` and `query_dataset()` then download from
`https://github.com/<repo>/releases/download/<tag>/<file>` without calling
Dataverse or the GitHub API, and the result carries a `release` attribute
(`"<repo>@<tag>"`) next to `doi`. Dataverse stays the source of truth:
`cite_dataset()` cites the DOI, and the bridge ends when the deposit catches
up. The first case is `mortalidade_sp`, whose ten table resources come from
`mortalidade-sp-2026-12-19` while `distritos` stays on Dataverse.

**Backups cover Dataverse outages.** A resource whose `backup_tag` column in
`data-raw/resources.csv` is filled gets a `backup` field with the same shape as
`release`. `get_dataset()` and `query_dataset()` always try Dataverse first,
because downloads there count towards the project's targets. `with_backup()`
reads the backup only when the call fails and `/api/info/version` does not
answer, so a withdrawn deposit is never served from its backup. Upload only
files whose MD5 matches the published file and whose license allows it.
`itbi_sp`, `iptu_sp`, and both Alvarás aliases have no backup because they carry
parcel or address identifiers that await a decision by the dataset owners.
`Rscript data-raw/build_registry.R --backups-only` refreshes the `backup` fields
without contacting Dataverse. When a deposit is updated or withdrawn, publish a
new backup or clear `backup_tag`.

Example registry entry (shown unwrapped):

```json
{
  "pemob_anual": {
    "doi": "10.60873/FK2/5XUNNW",
    "title": "Pesquisa Nacional de Mobilidade Urbana (PEMOB) [2019-2024]",
    "description": "Base anual e harmonizada (formato de painel) da PEMOB entre os anos de 2019 a 2024.",
    "theme": "Mobilidade",
    "region": "Brasil",
    "keywords": "Mobilidade Urbana; Gestão de Transportes; Transporte público; SIMU; Políticas de Mobilidade",
    "collection": "Pesquisa Nacional de Mobilidade Urbana (PEMOB) [2019-2024]",
    "project": "pemob",
    "access": "download",
    "resources": {
      "dados": {
        "title": "Bases anuais da PEMOB",
        "file_pattern": "^pemob_[0-9]{4}[.]",
        "formats": ["parquet", "tab", "xlsx"],
        "is_spatial": false,
        "years": ["2019", "2020", "2021", "2022", "2023", "2024"],
        "default": true
      }
    },
    "formats": ["parquet", "tab", "xlsx"],
    "is_spatial": false,
    "status": "active"
  }
}
```

**Server** is always `dataverse.datascience.insper.edu.br` — never ask the user to configure it.

**Identifier resolution.** `get_dataset()` accepts registered aliases only.
`get_dataverse()` resolves identifiers in this order:

1. Alias (e.g. `"iptu_sp"`) -> look up DOI in `inst/datasets.json`
2. DOI (e.g. `"10.60873/FK2/7IXFPX"`) -> use directly
3. Full URL (`https://doi.org/...`, a Dataverse `?persistentId=doi:...`
   landing page, or a bare `doi:` prefix) -> extract DOI

The `10.60873` and `10.48808` prefixes are served. Other DOIs abort with an
explicit message rather than being passed through.

## Dataverse Integration

All downloads go through the `dataverse` package (>= 0.3.15):

```r
dataverse::get_dataframe_by_name(
  filename   = "emb_diarios.tab",
  dataset    = "https://doi.org/10.60873/FK2/9MZGJL",
  original   = TRUE,
  .f         = \(x) readr::read_delim(x, delim = "\t"),
  server     = "dataverse.datascience.insper.edu.br"
)
```

Delimited text goes through `get_dataframe_by_name(original = TRUE)`. Binary
formats (rds, parquet, gpkg, geojson, xlsx, gzipped tables) download via
`dataverse::get_file_by_name()` and are parsed locally. File listing uses
`dataverse::dataset_files()`. Metadata fetching uses `dataverse::get_dataset()`.

## Discoverability

Pipelines are published as whole repositories, not as one script per dataset,
because a study normally produces several datasets across many files. The
mapping lives in `inst/projects.json` and is many-to-many: `faixa-azul`
produces three datasets, and some studies have no repository yet.
`open_project()` prints the study and opens its repo; repos marked `private`
are flagged before opening.

Historical replication scripts live in the organization repositories. Do not
reintroduce a local `replication_scripts/` mirror.

## Gotchas and idiosyncrasies

- **A registry title is not the Dataverse title.** They serve different readers
  and are allowed to differ. Do not "fix" one to match the other.
- **`is_geoportal` is not `is_spatial`.** The sheet's `is_geoportal` column
  means something else. Spatial status and formats come from the deposited
  extensions alone.
- **Secure room is permanent.** A `secure_room` catalog row carries no DOI by
  design and will never gain one. It is not a deposit waiting to happen.
- **Discontinued is not retired.** Delete a discontinued study from the sheet.
  Reserve `retired.csv` for deposits that were withdrawn or merged into a
  successor.
- **Archived is not retired either.** "Arquivado" keeps a row in the sheet
  for the curators and hides it from the package. `retired.csv` tombstones an
  alias that users may still call. A withdrawn deposit can need both.
- **One deposit, several aliases.** `pemob_anual` and `pemob_harmonizada` share
  a DOI, as do the three Maré aliases and the two Motiva ones. Each alias
  matches only its own files, so files owned by a sibling alias look uncovered
  when you audit one alias on its own.
- **Shapefile bundles stay out of `formats`.** Deposits ship `.zip` shapefile
  sets and `.csv.gz` tables. `formats` lists logical formats, so it reports
  `csv` rather than `gz` and never lists `zip`.
- **Dictionaries need wiring.** A `dict_*` workbook is not surfaced by default.
  Only `documentacao*` files and resources with a `documentation_pattern` reach
  `docs = TRUE`.
- **The package cannot publish.** Deposits are pushed by other people, so the
  registry follows the deposit and never the reverse. Track what is waiting in
  `data-raw/TODO.md`.
- **The sheet is the source of truth.** `data-raw/202603_Catalogo_Dados.xlsx`
  is a stale local snapshot. `build_registry.R` reads the live Google Sheet.
- **The catalog is a subset.** Many Insper Dataverse deposits are not curated
  into the package. Absence from `list_datasets()` is not a bug.
- **The release bridge is temporary.** Once the deposit holds the files, clear
  `release_tag` for those rows and rebuild. Release asset names flatten
  folders with `__` (`mortalidade_materna__causa_obito.csv` is
  `mortalidade_materna/causa_obito.csv`, see the release's `manifest.csv`),
  and Dataverse may publish the bare basenames. Check the deposited names and
  update `file_pattern` too, or the rebuild aborts with "matched no files".

## get_dataset() Flexible Parameters

Users can identify a dataset in several ways:

```r
get_dataset("iptu_sp")                          # by alias
get_dataset("pemob_anual", year = 2023)         # filter by year in filename
get_dataset("qualidade_ar_mare", resource = "pontos")
get_dataset("iptu_sp", format = "gpkg")
get_dataset("iptu_sp", docs = TRUE)             # also return documentation

# Any deposit, registered or not
get_dataverse("10.60873/FK2/AOLEOI", files = TRUE)
```

`docs = TRUE` returns a named list with `data` and `docs`: the `docs` element
is a `documentacao*.xlsx` workbook when the deposit carries one, otherwise a
named list of Dataverse metadata (title, description, authors, DOI, URL, year).

## Messaging Conventions

- Use `cli` for all user-facing messages (`cli_inform`, `cli_warn`, `cli_abort`)
- Progress for downloads via `cli_progress_step()`
- No `message()`, `warning()`, or `stop()` calls in user-facing code

## CRAN Compliance

- No `\dontrun{}` unless the example truly cannot run (e.g. requires network)
- All exported functions have `@examples`
- Network examples are gated with `@examplesIf live_examples()`: they run
  during `devtools::check()`, `devtools::run_examples()`, and pkgdown builds
  (`NOT_CRAN` / `IN_PKGDOWN`), and are skipped on CRAN, offline, or when the
  server is down
- `DESCRIPTION` has complete `Title`, `Description`, proper `Authors@R`
- No internet calls in tests — use `testthat::skip_if_offline()` or mock
- `R CMD check` passes with 0 errors, 0 warnings, 0 notes (except maintainer note)

## Python client

`python/` holds a Python package with the same functions and names. It is a
consumer only, so the registry is still built in R. The bundled JSON is copied
from `inst/` at build time and ignored by git. `python/tests/fixtures/golden.json`
records what R returns for a frozen registry. When a function that Python also
has changes behavior in R, rerun `python/tests/fixtures/make_golden.R` and
update Python in the same PR.

`python/tests/fixtures/live.json` records the columns and row counts R reads from
every file in the GitHub releases. Rerun `make_live.R` when the registry gets a
new `release` or `backup` tag, then run the live tests.

```bash
cd python
uv run --all-extras pytest
INSPERCIDADOS_LIVE=true uv run --all-extras pytest tests/test_live.py
uv run ruff check . && uv run ruff format .
```

## Development Commands

```r
devtools::load_all()      # load package
devtools::document()      # regenerate docs
devtools::check()         # full R CMD check
devtools::test()          # run tests
pkgdown::build_site()     # build website
```

Deposit and catalog work that waits on other people lives in
`data-raw/TODO.md`. Rebuilding the registry after a catalog edit runs
`data-raw/build_registry.R`.

## Key Dependencies

**Imports** (always available):

- `dataverse` (>= 0.3.15) — Dataverse API client
- `cli` — user messaging
- `jsonlite` — read inst/datasets.json
- `readr` — delimited text readers
- `rlang` — `check_installed()` for Suggests, `%||%` helper
- `tibble` — `list_datasets()` / `list_projects()` output
- `utils` — `browseURL` in `open_project()`
- `tools` — file-extension helpers

**Suggests** (loaded conditionally with `rlang::check_installed()`):

- `arrow` — Parquet file support
- `sf` — spatial GeoPackage and GeoJSON support
- `readxl` — Excel file support
- `curl` — server check in `live_examples()`
- `duckdb` (>= 1.5.5), `DBI`, `dbplyr`, `dplyr` — lazy queries in `query_dataset()`
- `lifecycle` — deprecation badge on `get_script()`
- `googlesheets4`, `janitor` — used only by `data-raw/build_registry.R`
- `knitr`, `rmarkdown`, `testthat`, `pkgdown` — vignettes, tests, website

Format preference in `get_dataset()` skips any format whose package is
missing, so the package stays usable with none of the Suggests installed.

## File Conventions

- Snake_case for all function and variable names
- One exported function per `.R` file, named after the function
- Internal helpers in `R/utils.R`
- `@keywords internal` + `@noRd` on all non-exported functions
