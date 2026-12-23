monitor_script <- file.path(
  testthat::test_path("..", ".."),
  "data-raw",
  "dataverse_monitor.R"
)
testthat::skip_if_not(file.exists(monitor_script), "data-raw is not available")
monitor <- new.env()
sys.source(monitor_script, envir = monitor)

test_that("only a server error counts as offline", {
  expect_equal(monitor$classify_status(200, TRUE), "online")
  expect_equal(monitor$classify_status(c(503, NA, 503), TRUE), "offline")
  expect_equal(monitor$classify_status(c(503, NA, 200), TRUE), "online")
})

test_that("a refused client or a silent network is not an outage", {
  expect_equal(monitor$classify_status(c(403, NA, NA), TRUE), "blocked")
  expect_equal(monitor$classify_status(c(NA, NA), TRUE), "unreachable")
  expect_equal(monitor$classify_status(c(NA, NA), FALSE), "unknown")
  expect_equal(monitor$classify_status(404, TRUE), "unknown")
})

test_that("status_changed() compares with the last conclusive check", {
  history <- data.frame(status = c("online", "offline", "unknown"))

  expect_true(monitor$status_changed("online", history))
  expect_false(monitor$status_changed("offline", history))
  expect_false(monitor$status_changed("blocked", history))
  expect_false(monitor$status_changed("offline", NULL))
})

test_that("summarise_status() counts days, not checks", {
  history <- data.frame(
    time = c(
      "2026-12-29T10:00:00-0300",
      "2026-12-30T10:00:00-0300",
      "2026-12-30T15:00:00-0300",
      "2026-12-31T10:00:00-0300",
      "2026-12-31T15:00:00-0300",
      "2027-01-01T10:00:00-0300",
      "2027-01-02T10:00:00-0300"
    ),
    status = c(
      "unreachable",
      "offline",
      "unreachable",
      "offline",
      "online",
      "online",
      "unknown"
    )
  )

  expect_equal(
    monitor$summarise_status(history),
    data.frame(
      month = c("2026-12", "2027-01"),
      days_checked = c(3L, 1L),
      days_offline = c(1L, 0L),
      days_unreachable = c(1L, 0L)
    )
  )
})

test_that("summarise_status() handles a log without conclusive checks", {
  history <- data.frame(time = "2026-12-29T10:00:00-0300", status = "unknown")

  expect_equal(nrow(monitor$summarise_status(history)), 0)
})

# Cumulative counts: file 1 has no row for December, which means no downloads.
monthly_metrics <- function() {
  return(data.frame(
    date = c("2026-11", "2027-01", "2026-12", "2027-01", "2026-12"),
    id = c(1, 1, 2, 2, 99),
    pid = NA,
    count = c(10, 14, 5, 8, 1000)
  ))
}

test_that("monthly_gains() turns cumulative file counts into dataset gains", {
  owners <- data.frame(id = c(1, 2), doi = "a")

  expect_equal(
    monitor$monthly_gains(monthly_metrics(), owners),
    data.frame(
      month = c("2026-11", "2026-12", "2027-01"),
      doi = "a",
      downloads = c(10, 5, 7)
    )
  )
})

test_that("read_metrics() rejects a response that is not the metrics table", {
  local_mocked_bindings(
    curl_fetch_memory = function(url, ...) {
      list(status_code = 200L, content = charToRaw("<html>login</html>"))
    },
    .package = "curl"
  )

  expect_error(monitor$read_metrics("https://example.org"), "metrics")
})

test_that("file_owners() keeps known files when a deposit cannot be listed", {
  known <- data.frame(id = c(1, 2), doi = c("gone", "a"))
  local_mocked_bindings(
    curl_fetch_memory = function(url, ...) {
      if (grepl("doi:gone$", url)) {
        return(list(status_code = 404L, content = charToRaw("{}")))
      }
      # File 2 was removed in version 2.
      body <- paste0(
        '{"data":[{"files":[{"dataFile":{"id":3}}]},',
        '{"files":[{"dataFile":{"id":2}},{"dataFile":{"id":3}}]}]}'
      )
      return(list(status_code = 200L, content = charToRaw(body)))
    },
    .package = "curl"
  )

  owners <- suppressMessages(
    monitor$file_owners(c("gone", "a"), known, "https://example.org")
  )

  expect_equal(owners$id, c(1, 2, 3))
  expect_equal(owners$doi, c("gone", "a", "a"))
})

test_that("github_downloads() counts data files only", {
  local_mocked_bindings(
    curl_fetch_memory = function(url, ...) {
      asset <- function(name, n) {
        sprintf('{"name":"%s","download_count":%d}', name, n)
      }
      body <- paste0(
        '[{"tag_name":"t","assets":[',
        paste(
          asset("dados.csv", 3),
          asset("manifest.csv", 50),
          asset("README.txt", 50),
          asset("Documentacao.xlsx", 50),
          sep = ","
        ),
        "]}]"
      )
      return(list(status_code = 200L, content = charToRaw(body)))
    },
    .package = "curl"
  )

  expect_equal(monitor$github_downloads()$downloads, 3)
})

test_that("monthly_report() leaves months without data empty", {
  history <- data.frame(time = "2027-01-01T10:00:00-0300", status = "offline")
  dataverse <- data.frame(month = "2026-12", doi = "a", downloads = 7)
  github <- data.frame(
    date = c("2027-01-01", "2027-01-02"),
    tag = "t",
    downloads = c(2, 5)
  )

  out <- monitor$monthly_report(history, dataverse, github)

  expect_equal(out$month, c("2026-12", "2027-01"))
  expect_equal(out$days_offline, c(NA, 1L))
  expect_equal(out$dataverse_downloads, c(7, NA))
  expect_equal(out$github_total, c(NA, 5))
  expect_no_error(monitor$monthly_report(history, NULL, NULL))
})
