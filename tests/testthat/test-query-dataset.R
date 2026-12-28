fake_files <- function(labels) {
  lapply(seq_along(labels), function(i) {
    list(label = labels[[i]], dataFile = list(id = 100L + i))
  })
}

test_that("parquet_file_urls() builds access URLs from file ids", {
  files <- fake_files(c("itbi.csv.gz", "itbi.parquet", "dict_itbi.xlsx"))

  out <- parquet_file_urls(files, "^itbi[.]", server = "example.org")

  expect_equal(out, "https://example.org/api/access/datafile/102?gbrecs=true")
})

test_that("parquet_file_urls() keeps every annual file when year is NULL", {
  files <- fake_files(c(
    "pemob_2023.parquet",
    "pemob_2024.parquet",
    "pemob_2024.xlsx",
    "pemob_harmonizada.parquet"
  ))

  out <- parquet_file_urls(files, "^pemob_[0-9]{4}[.]", server = "example.org")

  expect_equal(
    out,
    paste0(
      "https://example.org/api/access/datafile/",
      c(101, 102),
      "?gbrecs=true"
    )
  )
})

test_that("parquet_file_urls() writes large file ids in full", {
  files <- list(list(label = "itbi.parquet", dataFile = list(id = 100000L)))

  out <- parquet_file_urls(files, "^itbi[.]", server = "example.org")

  expect_equal(
    out,
    "https://example.org/api/access/datafile/100000?gbrecs=true"
  )
})

test_that("parquet_file_urls() filters by year", {
  files <- fake_files(c("pemob_2023.parquet", "pemob_2024.parquet"))

  out <- parquet_file_urls(
    files,
    "^pemob_[0-9]{4}[.]",
    year = 2024,
    server = "example.org"
  )

  expect_equal(out, "https://example.org/api/access/datafile/102?gbrecs=true")
})

test_that("parquet_file_urls() aborts when no parquet file matches", {
  files <- fake_files(c("pemob_2023.parquet", "pemob_2024.xlsx"))

  expect_snapshot(error = TRUE, {
    parquet_file_urls(files, "^pemob_[0-9]{4}[.]", year = 2024)
  })
})

test_that("read_parquet_sql() quotes and unions file URLs", {
  skip_if_not_installed("DBI")

  out <- read_parquet_sql(c("https://a.org/1", "https://a.org/it's"))

  expect_equal(
    out,
    paste0(
      "SELECT * FROM read_parquet(['https://a.org/1', ",
      "'https://a.org/it''s'], union_by_name = true)"
    )
  )
})

test_that("query_dataset() requires a registered alias", {
  skip_if_not_installed("duckdb", "1.5.5")
  skip_if_not_installed("dbplyr")

  expect_snapshot(error = TRUE, {
    query_dataset("10.60873/FK2/AOLEOI")
  })
})

test_that("query_dataset() rejects resources without parquet files", {
  skip_if_not_installed("duckdb", "1.5.5")
  skip_if_not_installed("dbplyr")

  expect_snapshot(error = TRUE, {
    query_dataset("embarques_mensais")
  })
})

test_that("query_dataset() validates year before querying", {
  skip_if_not_installed("duckdb", "1.5.5")
  skip_if_not_installed("dbplyr")

  expect_snapshot(error = TRUE, {
    query_dataset("pemob_anual", year = c(2023, 2024))
  })
})

test_that("query_dataset() rejects part of a year", {
  skip_if_not_installed("duckdb", "1.5.5")
  skip_if_not_installed("dbplyr")

  expect_error(query_dataset("pemob_anual", year = 20), "four digits")
})

test_that("duckdb_connection() loads a cached extension first", {
  skip_if_not_installed("DBI")
  skip_if_not_installed("duckdb")

  old <- .duckdb_cache$con
  .duckdb_cache$con <- NULL
  withr::defer(.duckdb_cache$con <- old)

  statements <- character()
  local_mocked_bindings(
    dbConnect = function(...) "connection",
    dbExecute = function(conn, statement) {
      statements <<- c(statements, statement)
      return(0L)
    },
    .package = "DBI"
  )
  local_mocked_bindings(
    duckdb = function(...) "driver",
    .package = "duckdb"
  )

  expect_identical(duckdb_connection(), "connection")
  expect_identical(statements[[1]], "LOAD httpfs")
  expect_false("INSTALL httpfs" %in% statements)
})

test_that("duckdb_connection() closes a failed connection", {
  skip_if_not_installed("DBI")
  skip_if_not_installed("duckdb")

  old <- .duckdb_cache$con
  .duckdb_cache$con <- NULL
  withr::defer(.duckdb_cache$con <- old)

  statements <- character()
  disconnected <- FALSE
  local_mocked_bindings(
    dbConnect = function(...) "connection",
    dbExecute = function(conn, statement) {
      statements <<- c(statements, statement)
      stop("extension unavailable")
    },
    dbDisconnect = function(conn, shutdown) {
      disconnected <<- TRUE
      return(TRUE)
    },
    .package = "DBI"
  )
  local_mocked_bindings(
    duckdb = function(...) "driver",
    .package = "duckdb"
  )

  expect_error(duckdb_connection(), "extension unavailable")
  expect_identical(statements, c("LOAD httpfs", "INSTALL httpfs"))
  expect_true(disconnected)
  expect_null(.duckdb_cache$con)
})

# Some deposited files were written without the version field that GeoParquet
# requires, and DuckDB refuses to open them by default.
test_that("query_dataset() reads GeoParquet files without a version", {
  skip_if_not_installed("duckdb", "1.5.5")
  skip_if_not_installed("dbplyr")
  skip_if_not_installed("arrow")

  path <- withr::local_tempfile(fileext = ".parquet")
  point <- as.raw(c(1, 1, rep(0, 19)))
  table <- arrow::arrow_table(
    id = 1L,
    geom = arrow::Array$create(list(point), type = arrow::binary())
  )
  table$metadata$geo <- paste0(
    '{"primary_column":"geom","columns":',
    '{"geom":{"encoding":"WKB","geometry_types":["Point"]}}}'
  )
  arrow::write_parquet(table, path)

  old <- .duckdb_cache$con
  .duckdb_cache$con <- NULL
  withr::defer({
    DBI::dbDisconnect(.duckdb_cache$con, shutdown = TRUE)
    .duckdb_cache$con <- old
  })
  # A real connection that skips the httpfs download and ~/.duckdb.
  real_duckdb <- duckdb::duckdb
  real_execute <- DBI::dbExecute
  local_mocked_bindings(
    duckdb = function(...) real_duckdb(shared_home = FALSE),
    .package = "duckdb"
  )
  local_mocked_bindings(
    dbExecute = function(conn, statement) {
      if (grepl("httpfs", statement)) {
        return(0L)
      }
      return(real_execute(conn, statement))
    },
    .package = "DBI"
  )
  local_mocked_bindings(
    registry_entry = function(...) {
      return(list(
        status = "active",
        resources = list(
          dados = list(
            file_pattern = "^dados[.]",
            formats = list("parquet"),
            release = list(repo = "a/b", tag = "t", files = "dados.parquet")
          )
        )
      ))
    },
    resolve_dataset = function(...) "10.60873/FK2/EXAMPLE",
    release_url = function(...) path
  )

  out <- dplyr::collect(suppressMessages(query_dataset("example")))

  expect_equal(out$id, 1L)
  expect_equal(out$geom[[1]], point)
})
