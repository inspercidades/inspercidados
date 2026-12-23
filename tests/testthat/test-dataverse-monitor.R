monitor_script <- file.path(
  testthat::test_path("..", ".."),
  "data-raw",
  "dataverse_monitor.R"
)
testthat::skip_if_not(file.exists(monitor_script), "data-raw is not available")
monitor <- new.env()
sys.source(monitor_script, envir = monitor)

test_that("classify_status() does not call a refused client an outage", {
  expect_equal(monitor$classify_status(200, TRUE), "online")
  expect_equal(monitor$classify_status(503, TRUE), "offline")
  expect_equal(monitor$classify_status(403, TRUE), "blocked")
})

test_that("classify_status() blames the server only with internet", {
  expect_equal(monitor$classify_status(NA_integer_, TRUE), "offline")
  expect_equal(monitor$classify_status(NA_integer_, FALSE), "unknown")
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
      "2026-12-30T10:00:00-0300",
      "2026-12-30T15:00:00-0300",
      "2026-12-31T10:00:00-0300",
      "2026-12-31T15:00:00-0300",
      "2027-01-01T10:00:00-0300",
      "2027-01-02T10:00:00-0300"
    ),
    status = c("offline", "offline", "offline", "online", "online", "unknown")
  )

  expect_equal(
    monitor$summarise_status(history),
    data.frame(
      month = c("2026-12", "2027-01"),
      days_checked = c(2L, 1L),
      days_offline = c(1L, 0L)
    )
  )
})

test_that("summarise_downloads() turns cumulative counts into monthly gains", {
  downloads <- data.frame(
    date = c(
      "2026-12-30",
      "2026-12-31",
      "2027-01-02",
      "2027-01-02",
      "2027-01-02"
    ),
    source = "dataverse",
    id = c("a", "a", "a", "a", "b"),
    downloads = c(100, 110, 114, 115, 500)
  )

  out <- monitor$summarise_downloads(downloads)

  expect_equal(out$month, c("2026-12", "2027-01"))
  expect_equal(out$gain, c(10, 5))
})
