#' Query a large dataset without downloading it
#'
#' Opens a registered parquet dataset as a lazy table backed by DuckDB.
#' DuckDB reads the file directly from Insper Dataverse and fetches only the
#' columns and row groups a query needs, so large datasets such as
#' `"itbi_sp"` can be filtered and summarised without loading them into
#' memory. Use dplyr verbs to build the query and [dplyr::collect()] to bring
#' the result into R.
#'
#' Only resources distributed as parquet can be queried; use [get_dataset()]
#' for the others. When a resource is split into annual files and `year` is
#' `NULL`, all years are combined into one table.
#'
#' Resources temporarily served from a GitHub release (see [get_dataset()])
#' are read from the release instead of Dataverse. Datasets with a backup copy
#' are read from the backup when Dataverse is offline.
#'
#' Geometry columns of spatial datasets come back as raw WKB bytes. After
#' [dplyr::collect()], convert them with `sf::st_as_sfc()`, as in the example
#' below, and set the coordinate reference system yourself. [get_dataset()]
#' returns an `sf` object directly.
#'
#' DuckDB loads `httpfs` from its shared extension cache or installs it on the
#' first call. The cache is stored under `~/.duckdb`.
#'
#' @inheritParams get_dataset
#' @param year An integer or character year used to keep a single annual file.
#'   When `NULL`, every annual file is included.
#'
#' @return A lazy [dbplyr][dbplyr::dbplyr] table (`tbl_duckdb_connection`)
#'   with the `"doi"` attribute set.
#'
#' @seealso [get_dataset()] to download a dataset into memory.
#'
#' @export
#' @examplesIf live_examples() && rlang::is_installed(c("dbplyr", "duckdb"))
#' itbi <- query_dataset("itbi_sp")
#'
#' # Transactions per year, computed by DuckDB
#' itbi |>
#'   dplyr::count(ano = dplyr::sql("year(data_de_transacao)")) |>
#'   dplyr::arrange(ano) |>
#'   dplyr::collect()
#'
#' @examplesIf live_examples() && rlang::is_installed(c("dbplyr","duckdb","sf"))
#' # Geometry arrives as WKB bytes; convert it to sf after collecting
#' areas <- query_dataset("areas_coleta_mare") |>
#'   dplyr::collect()
#' areas$geom <- sf::st_as_sfc(structure(areas$geom, class = "WKB"), crs = 4674)
#' areas <- sf::st_as_sf(areas)
query_dataset <- function(dataset, ..., resource = NULL, year = NULL) {
  rlang::check_dots_empty()
  rlang::check_installed(
    c("duckdb (>= 1.5.5)", "DBI", "dbplyr", "dplyr"),
    reason = "to query datasets lazily"
  )
  entry <- registry_entry(dataset)
  if (is.null(entry)) {
    cli::cli_abort(c(
      "{.fn query_dataset} requires a registered dataset alias.",
      "i" = paste0(
        "Run {.run inspercidados::list_datasets()} ",
        "to see available aliases."
      )
    ))
  }
  doi <- resolve_dataset(dataset)
  resource <- resolve_resource_name(entry, dataset, resource)
  definition <- entry[["resources"]][[resource]]
  if (
    !is.null(year) &&
      (!is.atomic(year) || length(year) != 1 || is.na(year))
  ) {
    cli::cli_abort("{.arg year} must be a single value or {.code NULL}.")
  }
  if (!"parquet" %in% unlist(definition[["formats"]])) {
    cli::cli_abort(c(
      "Resource {.val {resource}} of {.val {dataset}} has no parquet file.",
      "i" = "Use {.run inspercidados::get_dataset(\"{dataset}\")} instead."
    ))
  }

  read <- function(release) {
    return(open_parquet(definition, doi = doi, release = release, year = year))
  }
  return(with_backup(read, definition, doi))
}

# Opens the parquet files of one resource from Dataverse, or from a GitHub
# release when `release` is not NULL.
open_parquet <- function(definition, doi, release, year) {
  if (is.null(release)) {
    cli::cli_inform(c("i" = "Fetching file list for {.val {doi}}"))
    files <- dataverse::dataset_files(doi_to_url(doi), server = insper_server())
    urls <- parquet_file_urls(files, definition[["file_pattern"]], year = year)
  } else {
    cli::cli_inform(c(
      "i" = "Reading from GitHub release {.val {release$tag}}."
    ))
    urls <- release_parquet_urls(release, definition[["file_pattern"]], year)
  }

  con <- duckdb_connection()
  query <- read_parquet_sql(urls)
  data <- tryCatch(
    dplyr::tbl(con, dplyr::sql(query)),
    error = function(e) {
      class(e) <- c("inspercidados_request", class(e))
      rlang::cnd_signal(e)
    }
  )
  attr(data, "doi") <- doi
  if (!is.null(release)) {
    attr(data, "release") <- release_label(release)
  }
  return(data)
}
