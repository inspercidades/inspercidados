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

# Cumulative counts, repeated in months without downloads.
monthly_metrics <- function() {
  return(data.frame(
    date = c("2026-11", "2026-12", "2027-01", "2026-12", "2027-01", "2027-01"),
    id = c(1, 1, 1, 2, 2, 99),
    pid = NA,
    count = c(10, 10, 14, 5, 8, 1000)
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

local_metrics_response <- function(metrics, .env = parent.frame()) {
  body <- if (is.character(metrics)) {
    metrics
  } else {
    paste(
      utils::capture.output(utils::write.csv(metrics, row.names = FALSE)),
      collapse = "\n"
    )
  }
  local_mocked_bindings(
    curl_fetch_memory = function(url, ...) {
      list(status_code = 200L, content = charToRaw(body))
    },
    .package = "curl",
    .env = .env
  )
}

test_that("read_metrics() accepts a complete table", {
  local_metrics_response(monthly_metrics())

  expect_equal(nrow(monitor$read_metrics("https://example.org")), 6)
})

test_that("read_metrics() rejects responses that would misdate downloads", {
  metrics <- monthly_metrics()
  decrease <- metrics
  decrease$count[3] <- 4
  bad_date <- metrics
  bad_date$date[1] <- "2026"

  for (bad in list(
    "<html>login</html>",
    metrics[-2, ],
    rbind(metrics, metrics[1, ]),
    decrease,
    bad_date
  )) {
    local_metrics_response(bad)
    expect_error(monitor$read_metrics("https://example.org"), "metrics")
  }
})

test_that("file_owners() finds unlisted files by their DOI", {
  local_metrics_response("{}")
  metrics <- data.frame(id = c(7, 8), pid = c("doi:10.1/A/X", "doi:10.1/AB/X"))

  owners <- suppressMessages(
    monitor$file_owners("10.1/A", NULL, metrics, "https://example.org")
  )

  expect_equal(owners, data.frame(id = 7, doi = "10.1/A"))
})

test_that("file_owners() keeps known files when a deposit cannot be listed", {
  known <- data.frame(id = c(1, 2), doi = c("gone", "a"))
  local_mocked_bindings(
    curl_fetch_memory = function(url, ...) {
      if (grepl("doi:gone$", url)) {
        return(list(status_code = 404L, content = charToRaw("{}")))
      }
      if (grepl("doi:odd$", url)) {
        body <- '{"data":{"message":"not a list of versions"}}'
        return(list(status_code = 200L, content = charToRaw(body)))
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
    monitor$file_owners(
      c("gone", "odd", "a"),
      known,
      monthly_metrics(),
      "https://example.org"
    )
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
    time = c(
      "2027-01-02T10:00:00",
      "2027-01-02T10:00:00",
      "2027-01-02T11:00:00"
    ),
    tag = c("removed", "t", "t"),
    downloads = c(50, 2, 5)
  )

  out <- monitor$monthly_report(history, dataverse, github)

  expect_equal(out$month, c("2026-12", "2027-01"))
  expect_equal(out$days_offline, c(NA, 1L))
  expect_equal(out$dataverse_downloads, c(7, NA))
  expect_equal(out$github_total, c(NA, 5))
  expect_no_error(monitor$monthly_report(history, NULL, NULL))
})

test_that("check_server() records the code that explains the status", {
  codes <- c(503L, 403L, NA)
  local_mocked_bindings(
    curl_fetch_memory = function(url, ...) {
      code <- codes[[1]]
      codes <<- codes[-1]
      if (is.na(code)) {
        stop("timeout")
      }
      return(list(status_code = code, content = raw()))
    },
    .package = "curl"
  )

  expect_equal(
    monitor$check_server(attempts = 3, wait = 0),
    list(code = 503L, status = "offline")
  )
})

test_that("install_monitor() creates the LaunchAgents directory", {
  home <- withr::local_tempdir()
  plist <- file.path(home, "Library", "LaunchAgents", "monitor.plist")
  installer <- new.env()
  sys.source(monitor_script, envir = installer)
  installer$monitor_dir <- file.path(home, "monitor")
  installer$plist_path <- function() plist
  installer$unload_monitor <- function() "gui/123"
  installer$system2 <- function(command, args) {
    expect_identical(command, "launchctl")
    expect_identical(args, c("bootstrap", "gui/123", plist))
    expect_true(file.exists(plist))
    return(0L)
  }

  expect_false(dir.exists(dirname(plist)))
  expect_no_error(installer$install_monitor(monitor_script))
  expect_true(file.exists(plist))
})
