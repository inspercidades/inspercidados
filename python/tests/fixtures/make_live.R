# Writes live.json: the columns and row counts R reads from every file served
# by a GitHub release or backup. test_live.py reads the same files in Python.
# Rerun it from the repository root when those releases change:
#   Rscript python/tests/fixtures/make_live.R

suppressMessages(devtools::load_all(quiet = TRUE))
options(inspercidados.registry = "bundled")

describe <- function(data) {
  return(list(columns = as.list(names(data)), rows = nrow(data)))
}

describe_file <- function(file, copy, docs_pattern) {
  data <- read_release_file(
    file,
    copy,
    path_reader(file, detect_file_type(file))
  )
  out <- c(list(file = file), describe(data))
  workbook <- grep(docs_pattern, unlist(copy$files), perl = TRUE)
  if (length(workbook) > 0) {
    workbook <- unlist(copy$files)[[workbook[[1]]]]
    out$docs <- describe(read_release_file(workbook, copy, docs_reader(file)))
  }
  return(out)
}

# Files ----------------------------------------------------------------------

out <- list()
for (alias in names(active_registry())) {
  resources <- active_registry()[[alias]]$resources
  for (resource in names(resources)) {
    definition <- resources[[resource]]
    docs_pattern <- definition$documentation_pattern %||% "(?i)^documenta"
    for (source in intersect(c("release", "backup"), names(definition))) {
      copy <- definition[[source]]
      files <- grep(
        definition$file_pattern,
        unlist(copy$files),
        value = TRUE,
        perl = TRUE
      )
      cli::cli_inform("{alias} {resource}")
      for (file in files) {
        row <- describe_file(file, copy, docs_pattern)
        where <- list(alias = alias, resource = resource, source = source)
        out[[length(out) + 1L]] <- c(where, row)
      }
    }
  }
}

jsonlite::write_json(
  out,
  here::here("python", "tests", "fixtures", "live.json"),
  auto_unbox = TRUE,
  pretty = TRUE
)
