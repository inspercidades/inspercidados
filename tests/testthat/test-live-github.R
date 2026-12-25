test_that("the registry on GitHub is readable by this version", {
  skip_if_live_disabled()
  skip_if_not_installed("curl")

  for (file in names(.registry_fields)) {
    remote <- unwrap_registry(fetch_registry_file(file), file)
    expect_false(is.null(remote), label = paste("remote", file))
  }
})

test_that("every release and backup file is still published", {
  skip_if_live_disabled()
  reg <- active_registry()
  urls <- unlist(lapply(reg, function(entry) {
    lapply(entry[["resources"]], function(definition) {
      copies <- Filter(Negate(is.null), definition[c("release", "backup")])
      lapply(copies, function(x) release_url(x, unlist(x[["files"]])))
    })
  }))

  missing <- urls[vapply(
    urls,
    function(url) attr(curlGetHeaders(url), "status") != 200L,
    logical(1)
  )]

  expect_equal(unname(missing), character(0))
})
