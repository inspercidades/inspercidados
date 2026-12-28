# Writes golden.json: what the R package returns for a fixed set of calls. The
# Python tests make the same calls and compare. Rerun it from the repository
# root only when R behavior changes:
#   Rscript python/tests/fixtures/make_golden.R

suppressMessages(devtools::load_all(quiet = TRUE))
fixtures <- here::here("python", "tests", "fixtures")

# Frozen registry ------------------------------------------------------------

options(inspercidados.registry = "bundled")
frozen <- lapply(names(.registry_fields), function(file) {
  unwrap_registry(jsonlite::read_json(file.path(fixtures, "registry", file)), file)
})
names(frozen) <- names(.registry_fields)
assign("bundled", frozen, envir = .registry_cache)

# Calls ----------------------------------------------------------------------

# Result of one call: its value, or `error`/`warning` flags.
record <- function(fun, args) {
  warned <- FALSE
  value <- tryCatch(
    withCallingHandlers(
      suppressMessages(do.call(fun, args)),
      warning = function(w) {
        warned <<- TRUE
        invokeRestart("muffleWarning")
      }
    ),
    error = function(e) structure(list(), class = "failed")
  )
  if (inherits(value, "failed")) {
    return(list(args = args, error = TRUE))
  }
  return(list(args = args, warning = warned, value = value))
}

run <- function(fun, calls) {
  return(lapply(calls, function(args) record(fun, args)))
}

named <- function(...) {
  out <- list(...)
  names(out) <- names(out) %||% character(length(out))
  return(out)
}

datasets <- run(list_datasets, list(
  named(),
  named(include = "catalogued"),
  named(include = "all"),
  named(search = "PEMOB"),
  named(search = "MARÉ"),
  named(search = "^sinistros|faixa"),
  named(search = "zzz_no_match"),
  named(theme = "mobilidade"),
  named(region = "brasil"),
  named(project = "pemob"),
  named(spatial = TRUE),
  named(spatial = FALSE),
  named(search = "sinistros", spatial = FALSE, include = "all")
))

resources <- run(
  list_resources,
  lapply(c(names(frozen[["datasets.json"]]), "nope"), \(x) named(dataset = x))
)

projects <- run(list_projects, list(
  named(),
  named(project = "MARÉ"),
  named(project = "pemob"),
  named(project = "zzz")
))

landing <- "https://dataverse.datascience.insper.edu.br/dataset.xhtml?persistentId="
resolved <- run(resolve_dataset, lapply(
  c(
    names(frozen[["datasets.json"]]),
    "10.60873/FK2/TOXCRF",
    "10.48808/FK2/7A3HSJ",
    "10.60873/",
    "https://doi.org/10.60873/FK2/TOXCRF",
    "https://doi.org/10.60873/FK2/TOXCRF/",
    "http://doi.org/10.48808/FK2/7A3HSJ",
    "HTTPS://doi.org/10.60873/FK2/TOXCRF",
    paste0(landing, "doi:10.60873/FK2/TOXCRF"),
    paste0(landing, "doi:10.60873/FK2/TOXCRF&version=1.0"),
    "doi:10.60873/FK2/TOXCRF",
    "DOI:10.60873/FK2/TOXCRF",
    "10.7910/DVN/ABCDEF",
    "https://doi.org/10.7910/DVN/ABCDEF",
    "",
    "not_a_dataset"
  ),
  \(x) named(x = x)
))

pemob <- c(
  "README.txt", "Documentacao.xlsx", "pemob_2022.parquet", "pemob_2022.tab",
  "pemob_2023.parquet", "pemob_2023.tab", "pemob_2023.xlsx"
)
mixed <- c("dados.csv.gz", "dados.RDS", "mapa.GPKG", "metadados.csv", "foto.png")
select <- function(files, ...) {
  return(c(list(file_names = files), list(...)))
}
selected <- run(select_dv_file, list(
  select(pemob, filename = "pemob_2023.tab"),
  select(pemob, filename = "missing.csv"),
  select(pemob, filename = "README.txt"),
  select(pemob, year = 2023, prefer = c("tab", "parquet")),
  select(pemob, year = "2022", prefer = c("xlsx", "parquet")),
  select(pemob, year = 1999, prefer = "tab"),
  select(pemob, prefer = "tab"),
  select(pemob, prefer = "tab", strict = TRUE),
  select(pemob, prefer = "xlsx", strict = TRUE),
  select(pemob, prefer = "gpkg"),
  select(pemob, prefer = "gpkg", strict = TRUE),
  select(pemob, file_pattern = "2022\\.tab$", prefer = "parquet"),
  select(pemob, file_pattern = "^zzz", prefer = "tab"),
  select(pemob, file_pattern = "[", prefer = "tab"),
  select(mixed, prefer = c("gpkg", "csv")),
  select(mixed, prefer = c("csv", "gpkg")),
  select(mixed, prefer = "csv", file_pattern = "^dados"),
  select(c("Documentacao.xlsx", "Metadados - X.xlsx"), prefer = "xlsx"),
  select(c("Documentacao.xlsx", "dados.xlsx"), prefer = "xlsx"),
  select(c("README.txt", "notes.pdf"), prefer = "tab"),
  select(character(), prefer = "tab")
))

# Keep vectors as arrays even when they hold one element.
selected <- lapply(selected, function(x) {
  x$args$file_names <- I(x$args$file_names)
  if (!is.null(x$args$prefer)) {
    x$args$prefer <- I(x$args$prefer)
  }
  return(x)
})

# Deposit metadata as the dataverse package parses it. The first two entries were
# recorded from demo.dataverse.org.
metadata <- jsonlite::fromJSON(file.path(fixtures, "dataverse", "metadata.json"))
documentation <- lapply(metadata, function(meta) {
  fields <- meta$metadataBlocks$citation$fields
  return(list(
    title = extract_field(fields, "title"),
    description = extract_description(fields),
    authors = extract_authors(fields),
    year = extract_year(meta)
  ))
})

citations <- lapply(names(metadata), function(case) {
  testthat::local_mocked_bindings(
    get_dataset = function(...) metadata[[case]],
    .package = "dataverse"
  )
  formats <- c("text", "bibtex", "ris")
  names(formats) <- formats
  return(lapply(formats, function(format) {
    out <- NULL
    capture.output(
      suppressMessages(out <- cite_dataset("10.60873/FK2/TEST", format = format)),
      type = "message"
    )
    return(out)
  }))
})
names(citations) <- names(metadata)

jsonlite::write_json(
  list(
    list_datasets = datasets,
    list_resources = resources,
    list_projects = projects,
    resolve_dataset = resolved,
    select_dv_file = selected,
    documentation = documentation,
    citations = citations
  ),
  file.path(fixtures, "golden.json"),
  auto_unbox = TRUE,
  na = "null",
  pretty = TRUE
)
