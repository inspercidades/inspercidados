release_files <- c(
  paste0(
    "tabela_",
    rep(c(2019, 2020), each = 3),
    ".",
    c("csv", "parquet", "xlsx")
  ),
  "Documentacao.xlsx"
)

release_entry <- function() {
  return(list(
    doi = "10.60873/FK2/TEST",
    status = "active",
    resources = list(
      distritos = list(
        title = "Distritos",
        file_pattern = "^distritos[.]",
        formats = list("csv"),
        is_spatial = FALSE,
        years = list(),
        default = TRUE
      ),
      tabela = list(
        title = "Tabela",
        file_pattern = "^tabela_[0-9]{4}[.]",
        formats = list("csv", "parquet", "xlsx"),
        is_spatial = FALSE,
        years = list("2019", "2020"),
        default = FALSE,
        release = list(
          repo = "inspercidades/data-releases",
          tag = "test-tag",
          files = as.list(release_files)
        )
      )
    )
  ))
}

release_url <- function(file) {
  return(paste0(
    "https://github.com/inspercidades/data-releases/releases/download/",
    "test-tag/",
    file
  ))
}

# Mocks the registry and fails on any Dataverse call. Downloads are recorded
# in the returned environment and write a small file of the requested type.
local_release_mocks <- function(.env = parent.frame()) {
  state <- new.env()
  state$urls <- character()
  state$modes <- character()
  local_mocked_bindings(
    registry_entry = function(...) release_entry(),
    resolve_dataset = function(...) "10.60873/FK2/TEST",
    .env = .env
  )
  # Mocking dataverse's get_dataset() also rebinds the name in the test
  # environment, so the tests call inspercidados::get_dataset() explicitly.
  forbidden <- function(...) stop("Dataverse must not be contacted")
  local_mocked_bindings(
    dataset_files = forbidden,
    get_file_by_name = forbidden,
    get_dataframe_by_name = forbidden,
    get_dataset = forbidden,
    .package = "dataverse",
    .env = .env
  )
  local_mocked_bindings(
    download.file = function(url, destfile, method = "auto", ..., mode = "w") {
      state$urls <- c(state$urls, url)
      state$modes <- c(state$modes, mode)
      state$methods <- c(state$methods, method)
      if (grepl("[.]parquet$", url)) {
        arrow::write_parquet(data.frame(x = 1L, y = "a"), destfile)
      } else {
        writeLines(c("x,y", "1,a"), destfile)
      }
      return(invisible(0L))
    },
    .package = "utils",
    .env = .env
  )
  return(state)
}

test_that("get_dataset() downloads a release file in an explicit format", {
  state <- local_release_mocks()

  out <- suppressMessages(
    inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2020,
      format = "csv"
    )
  )

  expect_equal(state$urls, release_url("tabela_2020.csv"))
  expect_equal(state$modes, "wb")
  expect_equal(
    as.data.frame(out),
    data.frame(x = 1, y = "a"),
    ignore_attr = c("doi", "release")
  )
  expect_equal(attr(out, "doi"), "10.60873/FK2/TEST")
  expect_equal(attr(out, "release"), "inspercidades/data-releases@test-tag")
})

test_that("get_dataset() picks the default format from release files", {
  skip_if_not_installed("arrow")
  state <- local_release_mocks()

  out <- suppressMessages(inspercidados::get_dataset(
    "example",
    resource = "tabela",
    year = 2019
  ))

  expect_equal(state$urls, release_url("tabela_2019.parquet"))
  expect_equal(attr(out, "release"), "inspercidades/data-releases@test-tag")
})

# late_text.xlsx has 1,101 rows. `period` is empty and `code` is numeric until
# row 1,001, where both turn into text.
test_that("get_dataset() keeps Excel text that starts after row 1,000", {
  skip_if_not_installed("readxl")
  local_release_mocks()
  local_mocked_bindings(
    download.file = function(url, destfile, ...) {
      file.copy(test_path("fixtures", "late_text.xlsx"), destfile)
      return(invisible(0L))
    },
    .package = "utils"
  )

  expect_no_warning(
    out <- suppressMessages(inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2019,
      format = "xlsx",
      docs = TRUE
    ))
  )

  expect_named(out, c("data", "docs"))
  for (table in out) {
    expect_equal(table$period, rep(c(NA, "noite"), c(1000, 101)))
    expect_equal(table$code, c(as.character(1:1000), rep("A1", 101)))
  }
})

# The year is searched in the file names, and "20" is part of every one of them.
test_that("get_dataset() rejects part of a year before downloading", {
  state <- local_release_mocks()

  for (year in list(20, "20", 2019.5)) {
    expect_error(
      inspercidados::get_dataset(
        "example",
        resource = "tabela",
        year = year,
        format = "csv"
      ),
      "four digits"
    )
  }
  expect_length(state$urls, 0)
})

test_that("get_dataset() names the release tag when downloading", {
  local_release_mocks()

  expect_message(
    inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2019,
      format = "csv"
    ),
    "test-tag"
  ) |>
    suppressMessages()
})

test_that("get_dataset() validates year against release files", {
  local_release_mocks()

  expect_error(
    suppressMessages(inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2018
    )),
    "2018"
  )
})

test_that("get_dataset() reads the release documentation workbook", {
  skip_if_not_installed("readxl")
  state <- local_release_mocks()
  local_mocked_bindings(
    excel_sheets = function(path) c("Notas", "Dic. tabela_2019"),
    read_excel = function(path, sheet = 1L, ...) {
      if (identical(sheet, "Dic. tabela_2019")) {
        return(data.frame(term = "value"))
      }
      return(data.frame(note = "not the dictionary"))
    },
    .package = "readxl"
  )

  out <- suppressMessages(inspercidados::get_dataset(
    "example",
    resource = "tabela",
    year = 2019,
    format = "csv",
    docs = TRUE
  ))

  expect_named(out, c("data", "docs"))
  expect_equal(
    state$urls,
    release_url(c("tabela_2019.csv", "Documentacao.xlsx"))
  )
  expect_equal(as.data.frame(out$docs), data.frame(term = "value"))
  expect_equal(
    attr(out$data, "release"),
    "inspercidades/data-releases@test-tag"
  )
})

test_that("get_dataset() keeps Dataverse resources on Dataverse", {
  read_from <- NULL
  local_mocked_bindings(
    registry_entry = function(...) release_entry(),
    resolve_dataset = function(...) "10.60873/FK2/TEST",
    read_dv_file = function(filename, doi_url, ...) {
      read_from <<- c(filename, doi_url)
      return(data.frame(x = 1))
    }
  )
  local_mocked_bindings(
    dataset_files = function(...) list(list(label = "distritos.csv")),
    .package = "dataverse"
  )
  local_mocked_bindings(
    download.file = function(...) stop("GitHub must not be contacted"),
    .package = "utils"
  )

  out <- suppressMessages(get_dataset("example"))

  expect_equal(
    read_from,
    c("distritos.csv", "https://doi.org/10.60873/FK2/TEST")
  )
  expect_null(attr(out, "release"))
})

test_that("query_dataset() reads release parquet URLs", {
  skip_if_not_installed("duckdb", "1.5.5")
  skip_if_not_installed("dbplyr")
  local_release_mocks()
  urls <- list()
  local_mocked_bindings(
    duckdb_connection = function() "connection",
    read_parquet_sql = function(x) {
      urls[[length(urls) + 1L]] <<- x
      return("SELECT 1")
    }
  )
  local_mocked_bindings(
    tbl = function(src, from, ...) data.frame(),
    .package = "dplyr"
  )

  all_years <- suppressMessages(query_dataset("example", resource = "tabela"))
  one_year <- suppressMessages(
    query_dataset("example", resource = "tabela", year = 2020)
  )

  expect_equal(
    urls[[1]],
    release_url(c("tabela_2019.parquet", "tabela_2020.parquet"))
  )
  expect_equal(urls[[2]], release_url("tabela_2020.parquet"))
  expect_equal(attr(one_year, "doi"), "10.60873/FK2/TEST")
})

test_that("a failed release download aborts with the tag", {
  local_release_mocks()
  local_mocked_bindings(
    download.file = function(...) {
      warning("HTTP status was '404 Not Found'")
      stop("cannot open URL")
    },
    .package = "utils"
  )

  expect_error(
    suppressMessages(inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2019,
      format = "csv"
    )),
    "test-tag",
    class = "rlang_error"
  )
})

test_that("docs = TRUE returns NULL when the release has no workbook", {
  local_release_mocks()
  entry <- release_entry()
  entry$resources$tabela$release$files <- as.list(
    setdiff(release_files, "Documentacao.xlsx")
  )
  local_mocked_bindings(registry_entry = function(...) entry)

  expect_message(
    out <- inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2019,
      format = "csv",
      docs = TRUE
    ),
    "no documentation workbook"
  ) |>
    suppressMessages()
  expect_null(out$docs)
})

test_that("query_dataset() marks release results", {
  skip_if_not_installed("duckdb", "1.5.5")
  skip_if_not_installed("dbplyr")
  local_release_mocks()
  local_mocked_bindings(
    duckdb_connection = function() "connection",
    read_parquet_sql = function(x) "SELECT 1"
  )
  local_mocked_bindings(
    tbl = function(src, from, ...) data.frame(),
    .package = "dplyr"
  )

  out <- suppressMessages(query_dataset("example", resource = "tabela"))

  expect_equal(attr(out, "release"), "inspercidades/data-releases@test-tag")
})

test_that("a missing reader package stops before any download", {
  state <- local_release_mocks()
  local_mocked_bindings(path_reader = function(...) stop("reader missing"))

  expect_error(
    suppressMessages(inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2019,
      format = "csv"
    )),
    "reader missing"
  )
  expect_length(state$urls, 0)
})

test_that("documentation reads the dictionary sheet of the selected file", {
  skip_if_not_installed("readxl")
  read_sheet <- NULL
  local_mocked_bindings(
    excel_sheets = function(path) c("Notas", "Dic. time_series", "Dic. 2019"),
    read_excel = function(path, sheet = NULL, ...) {
      read_sheet <<- sheet
      return(data.frame())
    },
    .package = "readxl"
  )

  docs_reader("serie_temporal_distrito__time_series.parquet")("doc.xlsx")
  expect_equal(read_sheet, "Dic. time_series")

  docs_reader("recorte_2019__2019.csv")("doc.xlsx")
  expect_equal(read_sheet, "Dic. 2019")

  docs_reader("iptu_residencial.parquet")("doc.xlsx")
  expect_equal(read_sheet, 1L)
})

test_that("release downloads use libcurl", {
  state <- local_release_mocks()

  suppressMessages(inspercidados::get_dataset(
    "example",
    resource = "tabela",
    year = 2019,
    format = "csv"
  ))

  expect_equal(state$methods, "libcurl")
})

test_that("a nonzero download status aborts before parsing", {
  local_release_mocks()
  local_mocked_bindings(
    download.file = function(url, destfile, ...) {
      writeLines("x,y", destfile)
      return(1L)
    },
    .package = "utils"
  )

  expect_error(
    suppressMessages(inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2019,
      format = "csv"
    )),
    "test-tag",
    class = "rlang_error"
  )
})

test_that("docs = TRUE checks for readxl before any download", {
  state <- local_release_mocks()
  local_mocked_bindings(
    check_installed = function(pkg, ...) {
      if ("readxl" %in% pkg) stop("readxl missing")
    },
    .package = "rlang"
  )

  expect_error(
    suppressMessages(inspercidados::get_dataset(
      "example",
      resource = "tabela",
      year = 2019,
      format = "csv",
      docs = TRUE
    )),
    "readxl missing"
  )
  expect_length(state$urls, 0)
})
