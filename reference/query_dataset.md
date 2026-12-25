# Query a large dataset without downloading it

Opens a registered parquet dataset as a lazy table backed by DuckDB.
DuckDB reads the file directly from Insper Dataverse and fetches only
the columns and row groups a query needs, so large datasets such as
`"itbi_sp"` can be filtered and summarised without loading them into
memory. Use dplyr verbs to build the query and
[`dplyr::collect()`](https://dplyr.tidyverse.org/reference/compute.html)
to bring the result into R.

## Usage

``` r
query_dataset(dataset, ..., resource = NULL, year = NULL)
```

## Arguments

- dataset:

  A registered dataset alias, e.g. `"iptu_sp"`. See
  [`list_datasets()`](https://inspercidades.github.io/inspercidados/reference/list_datasets.md)
  for all aliases.

- ...:

  Must be empty. Arguments after `...` must be named.

- resource:

  The name of a logical resource within the registered dataset. When
  `NULL`, the resource marked as the default is used. See
  [`list_resources()`](https://inspercidades.github.io/inspercidados/reference/list_resources.md)
  for the available names.

- year:

  An integer or character year used to keep a single annual file. When
  `NULL`, every annual file is included.

## Value

A lazy
[dbplyr](https://dbplyr.tidyverse.org/reference/dbplyr-package.html)
table (`tbl_duckdb_connection`) with the `"doi"` attribute set.

## Details

Only resources distributed as parquet can be queried; use
[`get_dataset()`](https://inspercidades.github.io/inspercidados/reference/get_dataset.md)
for the others. When a resource is split into annual files and `year` is
`NULL`, all years are combined into one table.

Resources temporarily served from a GitHub release (see
[`get_dataset()`](https://inspercidades.github.io/inspercidados/reference/get_dataset.md))
are read from the release instead of Dataverse. Datasets with a backup
copy are read from the backup when Dataverse is offline.

Geometry columns of spatial datasets come back as raw WKB bytes. After
[`dplyr::collect()`](https://dplyr.tidyverse.org/reference/compute.html),
convert them with
[`sf::st_as_sfc()`](https://r-spatial.github.io/sf/reference/st_as_sfc.html),
as in the example below, and set the coordinate reference system
yourself.
[`get_dataset()`](https://inspercidades.github.io/inspercidados/reference/get_dataset.md)
returns an `sf` object directly.

DuckDB loads `httpfs` from its shared extension cache or installs it on
the first call. The cache is stored under `~/.duckdb`.

## See also

[`get_dataset()`](https://inspercidades.github.io/inspercidados/reference/get_dataset.md)
to download a dataset into memory.

## Examples

``` r
if (FALSE) { # live_examples() && rlang::is_installed(c("dbplyr", "duckdb"))
itbi <- query_dataset("itbi_sp")

# Transactions per year, computed by DuckDB
itbi |>
  dplyr::count(ano = dplyr::sql("year(data_de_transacao)")) |>
  dplyr::arrange(ano) |>
  dplyr::collect()
}
if (FALSE) { # live_examples() && rlang::is_installed(c("dbplyr", "duckdb", "sf"))
# Geometry arrives as WKB bytes; convert it to sf after collecting
areas <- query_dataset("areas_coleta_mare") |>
  dplyr::collect()
areas$geom <- sf::st_as_sfc(structure(areas$geom, class = "WKB"), crs = 4674)
areas <- sf::st_as_sf(areas)
}
```
