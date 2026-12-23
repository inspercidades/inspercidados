backup_label <- "inspercidades/data-releases@backup-tag"

# One resource on Dataverse with a backup copy that lacks the tab format, and
# one without a backup.
backup_entry <- function() {
  resource <- function(name, default) {
    list(
      title = name,
      file_pattern = paste0("^", name, "[.]"),
      formats = list("csv", "tab"),
      is_spatial = FALSE,
      years = list(),
      default = default
    )
  }
  dados <- resource("dados", TRUE)
  dados$backup <- list(
    repo = "inspercidades/data-releases",
    tag = "backup-tag",
    files = list("dados.csv")
  )
  return(list(
    doi = "10.60873/FK2/TEST",
    status = "active",
    resources = list(dados = dados, extra = resource("extra", FALSE))
  ))
}

http_error <- function(status) {
  return(function(...) stop("Dataverse failed (HTTP ", status, ")."))
}

# Mocks the registry, the server check, and both download routes. `listing`
# and `download` stand in for the Dataverse calls.
local_backup_mocks <- function(
  online,
  listing = http_error(503),
  download = http_error(503),
  .env = parent.frame()
) {
  state <- new.env()
  state$urls <- character()
  local_mocked_bindings(
    registry_entry = function(...) backup_entry(),
    resolve_dataset = function(...) "10.60873/FK2/TEST",
    server_online = function(...) online,
    read_dv_file = download,
    .env = .env
  )
  local_mocked_bindings(
    dataset_files = listing,
    .package = "dataverse",
    .env = .env
  )
  local_mocked_bindings(
    download.file = function(url, destfile, ...) {
      state$urls <- c(state$urls, url)
      state$timeout <- getOption("timeout")
      writeLines(c("x,y", "1,a"), destfile)
      return(invisible(0L))
    },
    .package = "utils",
    .env = .env
  )
  return(state)
}

list_backup_files <- function(...) {
  return(list(list(label = "dados.csv"), list(label = "dados.tab")))
}

test_that("get_dataset() reads the backup when Dataverse is offline", {
  state <- local_backup_mocks(online = FALSE)

  expect_message(
    out <- get_dataset("example"),
    "Dataverse is not responding"
  ) |>
    suppressMessages()

  expect_equal(
    state$urls,
    paste0(
      "https://github.com/inspercidades/data-releases/releases/download/",
      "backup-tag/dados.csv"
    )
  )
  expect_equal(out$x, 1)
  expect_equal(attr(out, "release"), backup_label)
  expect_equal(attr(out, "doi"), "10.60873/FK2/TEST")
})

test_that("get_dataset() reads the backup when only the download fails", {
  local_backup_mocks(online = FALSE, listing = list_backup_files)

  out <- suppressMessages(get_dataset("example", format = "csv"))

  expect_equal(attr(out, "release"), backup_label)
})

test_that("get_dataset() ignores the backup while Dataverse works", {
  state <- local_backup_mocks(
    online = TRUE,
    listing = list_backup_files,
    download = function(...) data.frame(x = 2)
  )

  out <- suppressMessages(get_dataset("example", format = "csv"))

  expect_equal(out$x, 2)
  expect_null(attr(out, "release"))
  expect_length(state$urls, 0)
})

# A withdrawn deposit answers 404 while the server is up. Serving its backup
# would undo the withdrawal.
test_that("get_dataset() does not serve a backup of a withdrawn deposit", {
  state <- local_backup_mocks(online = TRUE, listing = http_error(404))

  expect_error(suppressMessages(get_dataset("example")), "HTTP 404")
  expect_length(state$urls, 0)
})

test_that("get_dataset() says when an offline dataset has no backup", {
  state <- local_backup_mocks(online = FALSE)

  expect_error(
    suppressMessages(get_dataset("example", resource = "extra")),
    "no backup copy"
  )
  expect_length(state$urls, 0)
})

test_that("get_dataset() names the formats the backup has", {
  local_backup_mocks(online = FALSE)

  expect_error(
    suppressMessages(get_dataset("example", format = "tab")),
    "Available formats: \"csv\""
  )
})

test_that("release downloads allow more than R's default minute", {
  withr::local_options(timeout = 60)
  state <- local_backup_mocks(online = FALSE)

  suppressMessages(get_dataset("example"))

  expect_gte(state$timeout, 600)
  expect_equal(getOption("timeout"), 60)
})

test_that("query_dataset() reads the backup when Dataverse is offline", {
  skip_if_not_installed("duckdb", "1.5.5")
  skip_if_not_installed("dbplyr")
  entry <- backup_entry()
  entry$resources$dados$formats <- list("parquet")
  entry$resources$dados$backup$files <- list("dados.parquet")
  local_backup_mocks(online = FALSE)
  urls <- NULL
  local_mocked_bindings(
    registry_entry = function(...) entry,
    duckdb_connection = function() "connection",
    read_parquet_sql = function(x) {
      urls <<- x
      return("SELECT 1")
    }
  )
  local_mocked_bindings(
    tbl = function(src, from, ...) data.frame(),
    .package = "dplyr"
  )

  out <- suppressMessages(query_dataset("example"))

  expect_match(urls, "backup-tag/dados.parquet", fixed = TRUE)
  expect_equal(attr(out, "release"), backup_label)
})
