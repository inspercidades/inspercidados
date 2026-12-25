test_that("the live preflight accepts a reachable Dataverse API", {
  local_mocked_bindings(
    curl_fetch_memory = function(url, handle) {
      expect_equal(
        url,
        paste0("https://", insper_server(), "/api/info/version")
      )
      return(list(status_code = 200L))
    },
    .package = "curl"
  )

  expect_no_error(check_live_dataverse())
})

test_that("the live preflight reports blocked and unavailable HTTP responses", {
  local_mocked_bindings(
    curl_fetch_memory = function(...) list(status_code = status),
    .package = "curl"
  )

  status <- 403L
  expect_error(check_live_dataverse(), "Dataverse.*HTTP 403")
  status <- 503L
  expect_error(check_live_dataverse(), "Dataverse.*HTTP 503")
})

test_that("the live preflight reports a transport failure", {
  local_mocked_bindings(
    curl_fetch_memory = function(...) cli::cli_abort("Connection timed out."),
    .package = "curl"
  )

  error <- expect_error(
    check_live_dataverse(),
    "Could not reach Insper Dataverse"
  )
  expect_match(
    conditionMessage(error$parent),
    "Connection timed out",
    fixed = TRUE
  )
})
