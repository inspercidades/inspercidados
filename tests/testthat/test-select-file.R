test_that("detect_file_type() maps extensions, including gzipped text", {
  expect_equal(detect_file_type("a.parquet"), "parquet")
  expect_equal(detect_file_type("a.TSV"), "tab")
  expect_equal(detect_file_type("a.xls"), "xlsx")
  expect_equal(detect_file_type("a.csv.gz"), "csv_gz")
  expect_equal(detect_file_type("a.tab.gz"), "tab_gz")
  expect_equal(detect_file_type("a.txt.gz"), "gz")
  expect_equal(detect_file_type("README.txt"), "unknown")
})

test_that("effective_ext() looks through .gz", {
  expect_equal(
    effective_ext(c("a.csv.gz", "b.RDS", "c.gpkg")),
    c("csv", "rds", "gpkg")
  )
  expect_equal(
    effective_ext(c(first = "a.csv.gz", second = "b.RDS")),
    c("csv", "rds")
  )
  expect_equal(effective_ext(character()), character())
})

test_that("binary readers keep extensions and remove temporary files", {
  bytes <- charToRaw("test payload")
  temporary_path <- NULL

  testthat::local_mocked_bindings(
    get_file_by_name = function(...) bytes,
    .package = "dataverse"
  )

  result <- read_binary_dv_file(
    "legacy.xls",
    "https://doi.org/10.60873/FK2/TEST",
    "dataverse.example",
    function(path) {
      temporary_path <<- path
      list(
        bytes = readBin(path, what = "raw", n = length(bytes)),
        extension = tools::file_ext(path)
      )
    }
  )

  expect_equal(result$bytes, bytes)
  expect_equal(result$extension, "xls")
  expect_equal(file.exists(temporary_path), FALSE)
})

test_that("filter_dv_format() treats format as a strict selector", {
  files <- c("dados_2023.tab", "dados_2024.parquet")
  parquet <- filter_dv_format(files, "parquet")

  expect_equal(parquet, "dados_2024.parquet")
  expect_snapshot(error = TRUE, {
    select_dv_file(parquet, year = 2023, strict = TRUE)
  })
})

test_that("format_priority() puts spatial formats first for spatial data", {
  skip_if_not_installed("sf")

  expect_equal(format_priority(TRUE)[[1]], "gpkg")
  expect_equal(format_priority(FALSE)[[1]], "rds")
})

files <- c(
  "README.txt",
  "Documentacao.xlsx",
  "pemob_2022.parquet",
  "pemob_2022.tab",
  "pemob_2023.parquet",
  "pemob_2023.tab",
  "pemob_2023.xlsx"
)

test_that("select_dv_file() returns an exact filename", {
  expect_equal(
    select_dv_file(files, filename = "pemob_2023.tab"),
    "pemob_2023.tab"
  )
  expect_error(select_dv_file(files, filename = "missing.csv"), "not found")
})

test_that("select_dv_file() follows the preferred format order", {
  out <- select_dv_file(files, year = 2023, prefer = c("tab", "parquet"))

  expect_equal(out, "pemob_2023.tab")
})

test_that("select_dv_file() applies file_pattern", {
  out <- select_dv_file(files, file_pattern = "2022\\.tab$")

  expect_equal(out, "pemob_2022.tab")
  expect_error(
    select_dv_file(files, file_pattern = "^zzz"),
    "No files matched pattern"
  )
})

test_that("select_dv_file() needs a full year", {
  expect_error(select_dv_file(files, year = 20), "four digits")
  expect_error(select_dv_file(files, year = "202"), "four digits")
  expect_equal(
    select_dv_file(files, year = "2023", prefer = "tab"),
    select_dv_file(files, year = 2023, prefer = "tab")
  )
})

test_that("get_dataverse() rejects part of a year before any request", {
  local_mocked_bindings(
    dataset_files = function(...) stop("Dataverse must not be contacted"),
    .package = "dataverse"
  )

  for (files in c(TRUE, FALSE)) {
    expect_error(
      get_dataverse("10.60873/FK2/TEST", year = 20, files = files),
      "four digits"
    )
  }
})

test_that("select_dv_file() errors on a year with no files", {
  expect_error(select_dv_file(files, year = 1999), "No files matched")
})

test_that("select_dv_file() warns for tied winning-format files", {
  expect_warning(
    out <- select_dv_file(files, prefer = "tab"),
    "Multiple"
  )
  expect_equal(out, "pemob_2022.tab")
})

test_that("select_dv_file() rejects ambiguous files in strict mode", {
  expect_snapshot(error = TRUE, {
    select_dv_file(files, prefer = "tab", strict = TRUE)
  })
})

test_that("select_dv_file() never returns a documentation workbook", {
  out <- select_dv_file(c("Documentacao.xlsx", "dados.xlsx"), prefer = "xlsx")

  expect_equal(out, "dados.xlsx")
  expect_error(
    select_dv_file(c("Documentacao.xlsx", "Metadados - X.xlsx")),
    "only documentation"
  )
})

test_that("select_dv_file() errors when no data files exist", {
  expect_error(select_dv_file(c("README.txt", "notes.pdf")), "No data files")
})

test_that("file selection remains deterministic for large deposits", {
  years <- rep(2000:2024, each = 200)
  file_names <- sprintf(
    "table_%d_%04d.%s",
    years,
    seq_along(years),
    rep(c("csv", "parquet"), length.out = length(years))
  )
  target <- "table_2024_4999.csv"

  expect_equal(
    select_dv_file(
      file_names,
      filename = target,
      prefer = c("parquet", "csv")
    ),
    target
  )
  expect_equal(
    select_dv_file(
      file_names,
      year = 2024,
      file_pattern = "4999[.]csv$",
      prefer = c("parquet", "csv")
    ),
    target
  )
})

test_that("extension detection handles large mixed-case file lists", {
  file_names <- rep(
    c("table.CSV.GZ", "data.PARQUET", "map.GPKG", "book.XLSX"),
    2500
  )

  expect_length(effective_ext(file_names), 10000)
  expect_equal(
    table(effective_ext(file_names)),
    table(rep(c("csv", "parquet", "gpkg", "xlsx"), 2500))
  )
})

test_that("select_dv_file() rejects malformed selectors", {
  expect_snapshot(error = TRUE, {
    select_dv_file(files, filename = c("a.csv", "b.csv"))
  })
  expect_snapshot(error = TRUE, {
    select_dv_file(files, file_pattern = NA_character_)
  })
  expect_snapshot(error = TRUE, {
    select_dv_file(files, file_pattern = "[")
  })
  expect_snapshot(error = TRUE, {
    select_dv_file(files, year = c(2022, 2023))
  })
})
