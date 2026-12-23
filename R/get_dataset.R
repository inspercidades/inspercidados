#' Download a dataset from Insper Dataverse
#'
#' Downloads a registered dataset into R as a tibble or `sf` object. Identify
#' the dataset by its short alias; use [get_dataverse()] for a DOI or URL.
#'
#' A Dataverse deposit may contain several logical resources, each distributed
#' in several formats. Use `resource` to select the logical dataset and
#' `format` to select its representation. Deposits with one resource, or a
#' declared default, need neither argument.
#'
#' A few resources are temporarily served from a GitHub release while their
#' Dataverse deposit is updated. `get_dataset()` downloads them from the
#' release without any change in how they are requested, says so in a
#' message, and sets a `"release"` attribute on the result. The `"doi"`
#' attribute and [cite_dataset()] still point to the Dataverse deposit.
#'
#' Some datasets also have a backup copy in a GitHub release. When Insper
#' Dataverse is offline, `get_dataset()` reads the backup, says so in a
#' message, and sets the same `"release"` attribute. A backup may offer fewer
#' formats and usually has no documentation workbook.
#'
#' When `format` is omitted, spatial resources prefer GeoPackage and GeoJSON;
#' other resources prefer RDS, Parquet, delimited text, and Excel. Formats that
#' need an uninstalled suggested package are skipped.
#'
#' @param dataset A registered dataset alias, e.g. `"iptu_sp"`. See
#'   [list_datasets()] for all aliases.
#' @param ... Must be empty. Arguments after `...` must be named.
#' @param resource The name of a logical resource within the registered
#'   dataset. When `NULL`, the resource marked as the default is used. See
#'   [list_resources()] for the available names.
#' @param year An integer or character year used to filter files when a dataset
#'   contains several annual files (e.g. `year = 2023`).
#' @param format An optional file format, such as `"parquet"`, `"gpkg"`, or
#'   `"xlsx"`. The format must be available for the selected resource.
#' @param docs Logical. If `TRUE`, returns a named list with two elements:
#'   `data` (the downloaded tibble/sf object) and `docs`. When the dataset
#'   has a documentation workbook, that file is downloaded and returned as a
#'   tibble. Otherwise `docs` is a named list of metadata fetched from
#'   Dataverse (title, description, authors, DOI, URL, year), or `NULL` for
#'   a resource served from a GitHub release. Default is `FALSE`.
#'
#' @return When `docs = FALSE` (default): a [tibble][tibble::tibble] or `sf`
#'   object with the `"doi"` attribute set, plus a `"release"` attribute
#'   (`"<repo>@<tag>"`) when the file came from a GitHub release. When
#'   `docs = TRUE`: a named list with elements `data` and `docs`.
#'
#' @export
#' @examplesIf live_examples()
#' # By alias
#' embarques <- get_dataset("embarques_mensais")
#'
#' # Pick one year from a multi-year dataset
#' pemob_2023 <- get_dataset("pemob_anual", year = 2023)
#'
#' # Pick a resource and an explicit format
#' pontos <- get_dataset(
#'   "qualidade_ar_mare",
#'   resource = "pontos",
#'   format = "gpkg"
#' )
#'
#' # Return the data with its documentation
#' result <- get_dataset("embarques_mensais", docs = TRUE)
#' result$docs
#'
#' @examplesIf live_examples() && requireNamespace("sf", quietly = TRUE)
#' # Spatial datasets return an sf object
#' faixa_azul <- get_dataset("faixa_azul_sp")
get_dataset <- function(
  dataset,
  ...,
  resource = NULL,
  year = NULL,
  format = NULL,
  docs = FALSE
) {
  rlang::check_dots_empty()
  entry <- registry_entry(dataset)
  if (is.null(entry)) {
    cli::cli_abort(c(
      "{.fn get_dataset} requires a registered dataset alias.",
      "i" = "Use {.fn get_dataverse} to download a DOI or Dataverse URL."
    ))
  }
  doi <- resolve_dataset(dataset)
  resources <- entry[["resources"]]
  resource <- resolve_resource_name(entry, dataset, resource)
  definition <- resources[[resource]]
  if (
    !is.null(year) &&
      (!is.atomic(year) || length(year) != 1 || is.na(year))
  ) {
    cli::cli_abort("{.arg year} must be a single value or {.code NULL}.")
  }

  spatial <- isTRUE(definition[["is_spatial"]])
  if (spatial && is.null(format) && !rlang::is_installed("sf")) {
    cli::cli_warn(c(
      "Dataset {.val {dataset}} contains spatial data.",
      "i" = "Install {.pkg sf} to read it as an {.cls sf} object.",
      "i" = "Falling back to a non-spatial format."
    ))
  }

  if (
    !is.null(format) &&
      (!is.character(format) || length(format) != 1 || is.na(format))
  ) {
    cli::cli_abort("{.arg format} must be a single string or {.code NULL}.")
  }

  call <- rlang::current_env()
  read <- function(release) {
    return(read_resource(
      definition,
      resource = resource,
      doi = doi,
      release = release,
      year = year,
      format = format,
      docs = docs,
      call = call
    ))
  }
  return(with_backup(read, definition, doi))
}

# Reads one resource from Dataverse, or from a GitHub release when `release`
# is not NULL.
read_resource <- function(
  definition,
  resource,
  doi,
  release,
  year,
  format,
  docs,
  call
) {
  doi_url <- doi_to_url(doi)
  server <- insper_server()
  spatial <- isTRUE(definition[["is_spatial"]])
  if (is.null(release)) {
    cli::cli_inform(c("i" = "Fetching file list for {.val {doi}}"))
    files <- dataverse::dataset_files(doi_url, server = server)
    all_names <- vapply(files, function(f) f[["label"]], character(1))
  } else {
    all_names <- unlist(release[["files"]], use.names = FALSE)
  }
  file_names <- all_names

  own_pattern <- definition[["file_pattern"]]
  keep <- grepl(own_pattern, file_names, perl = TRUE)
  if (!any(keep)) {
    cli::cli_abort(
      c(
        "No files in {.val {doi}} matched resource {.val {resource}}.",
        "i" = "The deposit may have been restructured; please report this.",
        "i" = "Files present: {.val {file_names}}"
      ),
      call = call
    )
  }
  file_names <- file_names[keep]

  resource_formats <- unlist(definition[["formats"]], use.names = FALSE)
  if (!is.null(release)) {
    # A backup copy may lack some of the deposited formats.
    resource_formats <- intersect(resource_formats, effective_ext(file_names))
  }
  if (!is.null(format)) {
    format <- tolower(format)
    if (!format %in% resource_formats) {
      cli::cli_abort(
        c(
          paste0(
            "Format {.val {format}} is not available for resource ",
            "{.val {resource}}."
          ),
          "i" = "Available formats: {.val {resource_formats}}"
        ),
        call = call
      )
    }
  }
  file_names <- filter_dv_format(file_names, format)

  target <- select_dv_file(
    file_names,
    year = year,
    prefer = format %||% format_priority(spatial),
    strict = TRUE
  )
  ftype <- detect_file_type(target)

  doc_file <- all_names[
    tools::file_ext(tolower(all_names)) %in% c("xlsx", "xls")
  ]
  documentation_pattern <- definition[["documentation_pattern"]]
  if (is.null(documentation_pattern)) {
    doc_file <- doc_file[grepl("^documenta", doc_file, ignore.case = TRUE)]
  } else {
    doc_file <- doc_file[grepl(documentation_pattern, doc_file, perl = TRUE)]
  }

  # Check every reader before the first download.
  if (docs && length(doc_file) > 0) {
    rlang::check_installed("readxl", reason = "to read documentation files")
  }

  if (is.null(release)) {
    cli::cli_inform(c("i" = "Downloading {.val {target}}"))
    data <- read_dv_file(target, doi_url, server, ftype)
  } else {
    cli::cli_inform(c(
      "i" = paste0(
        "Downloading {.val {target}} from GitHub release ",
        "{.val {release$tag}}."
      )
    ))
    data <- read_release_file(target, release, path_reader(target, ftype))
    attr(data, "release") <- release_label(release)
  }
  attr(data, "doi") <- doi

  if (!docs) {
    return(data)
  }

  if (length(doc_file) > 0) {
    cli::cli_inform(c(
      "i" = "Loading documentation from {.val {doc_file[[1]]}}"
    ))
    if (is.null(release)) {
      docs_out <- read_binary_dv_file(
        doc_file[[1]],
        doi_url,
        server,
        docs_reader(target)
      )
    } else {
      docs_out <- read_release_file(
        doc_file[[1]],
        release,
        docs_reader(target)
      )
    }
  } else if (!is.null(release)) {
    cli::cli_inform(c(
      "!" = "Release {.val {release$tag}} has no documentation workbook."
    ))
    docs_out <- NULL
  } else {
    cli::cli_inform(c("i" = "Fetching documentation from Dataverse metadata"))
    meta <- dataverse::get_dataset(doi_url, server = server)
    fields <- meta$metadataBlocks$citation$fields
    docs_out <- list(
      title = extract_field(fields, "title"),
      description = extract_description(fields),
      authors = extract_authors(fields),
      doi = doi,
      url = paste0("https://doi.org/", doi),
      year = extract_year(meta)
    )
  }

  return(list(data = data, docs = docs_out))
}
