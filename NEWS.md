# inspercidados 0.7.3

- Fixed `year` matching part of a year in `get_dataset()`, `query_dataset()`, and `get_dataverse()`. `year = 20` matched the files of every year since 2000. It must now have four digits.
- Fixed `list_datasets()` treating any `spatial` value other than `TRUE`, such as `1` or `"yes"`, as `FALSE`. `spatial` must now be `TRUE`, `FALSE`, or `NULL`.
- Fixed `cite_dataset(format = "bibtex")` for datasets with several authors, which are now separated by `and` instead of semicolons.

# inspercidados 0.7.2

- Fixed `get_dataset(format = "xlsx")` returning empty columns when their text starts after row 1,000. The known cases are `turno_do_dia` and `mes` in `ilhas_calor_mare`, and `mes` in `qualidade_ar_mare`.
- Changed Excel columns that mix numbers or dates with later text to come back as text. Before, the later text became `NA`.

# inspercidados 0.7.1

- Fixed `query_dataset()` for spatial datasets whose parquet files DuckDB refused to open with "Geoparquet metadata does not have a version".
- Changed `query_dataset()` to always return geometry columns as raw WKB bytes. Files that DuckDB could already open used to return a `GEOMETRY` column.

# inspercidados 0.7.0

- Added backup copies for part of the catalog. When Insper Dataverse is offline, `get_dataset()` and `query_dataset()` read the copy from a GitHub release, say so in a message, and set a `release` attribute on the result. Dataverse is still tried first.
- Changed the error for datasets without a backup to say that Dataverse is not responding.
- Changed release downloads to allow up to 10 minutes instead of R's default of 60 seconds.

# inspercidados 0.6.0

- Added ten table resources to `mortalidade_sp` (time series, 2019 snapshot, relative-risk trends, and maternal mortality tables). They are served from a temporary GitHub release until the Dataverse deposit catches up. `get_dataset()` says so when downloading and sets a `release` attribute on the result.
- Added `query_dataset()` support for resources served from a GitHub release.
- Changed `get_dataset(docs = TRUE)` to read the workbook's `Dic. <table>` sheet for the selected file when one exists, instead of always the first sheet.
- Release-served resources need version 0.6.0. Version 0.5.0 reads the updated registry and lists them, but cannot download them.

# inspercidados 0.5.0

- Added the 2004–2021 Alvarás deposit as `alvaras_sp_2004_2021`, alongside the existing 2010–2024 `alvaras_sp`.
- Updated `get_dataset(docs = TRUE)` to return dictionary workbooks for datasets that provide them.
- Added `query_dataset()`, which opens a parquet dataset as a lazy DuckDB table that reads from Dataverse without downloading the whole file.
- Changed the registry to load from GitHub once per session, so datasets added after a release appear without reinstalling. The package falls back to its shipped copy when GitHub cannot be reached, and `options(inspercidados.registry = "bundled")` forces the shipped copy.

# inspercidados 0.4.0

- Added `list_resources()`, which lists the logical datasets, years, formats, and defaults within a registered deposit.
- Added validation for malformed `get_dataverse()` file selectors.
- Changed `get_dataset()` to select a logical `resource` before choosing a file `format`. This is a breaking change.
- Moved raw `filename` and `file_pattern` selection from `get_dataset()` to `get_dataverse()`. Unregistered DOIs now go through `get_dataverse()`.
- Renamed `browse_project()` to `open_project()` to avoid a conflict with `usethis::browse_project()`. `browse_project()` still works but warns.
- Deprecated `get_script()` in favor of `open_project()`, since pipelines are now published as repositories.
