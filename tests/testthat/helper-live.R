# Only the scheduled workflow and developers who opt in use the live services.
skip_if_live_disabled <- function() {
  testthat::skip_on_cran()
  testthat::skip_if(
    !isTRUE(as.logical(Sys.getenv("INSPERCIDADOS_RUN_LIVE", "false"))),
    "INSPERCIDADOS_RUN_LIVE is not set"
  )
  return(invisible(TRUE))
}

check_live_dataverse <- function() {
  url <- paste0("https://", insper_server(), "/api/info/version")
  handle <- curl::new_handle(connecttimeout = 5, timeout = 15)
  response <- tryCatch(
    curl::curl_fetch_memory(url, handle = handle),
    error = function(error) {
      cli::cli_abort(
        "Could not reach Insper Dataverse. Live Dataverse tests were not run.",
        parent = error,
        call = NULL
      )
    }
  )
  if (response$status_code != 200L) {
    cli::cli_abort(
      c(
        "Insper Dataverse version probe returned HTTP {response$status_code}.",
        "i" = "Live Dataverse tests were not run."
      ),
      call = NULL
    )
  }
  return(invisible(TRUE))
}

# Several aliases share one deposit, so file listings are cached for the
# whole test run. Errors are cached too, as a character message.
.live_cache <- new.env(parent = emptyenv())

live_file_names <- function(doi) {
  if (!is.null(.live_cache[[doi]])) {
    return(.live_cache[[doi]])
  }
  out <- tryCatch(
    {
      files <- dataverse::dataset_files(
        doi_to_url(doi),
        server = insper_server()
      )
      vapply(files, function(f) f[["label"]], character(1))
    },
    error = function(e) structure(conditionMessage(e), class = "live_error")
  )
  assign(doi, out, envir = .live_cache)
  return(out)
}

# Files that belong to one registered resource.
# Release-bridge resources are not on Dataverse yet, so they use the release
# file list from the registry.
live_resource_files <- function(entry, resource) {
  release <- entry[["resources"]][[resource]][["release"]]
  file_names <- if (is.null(release)) {
    live_file_names(entry[["doi"]])
  } else {
    unlist(release[["files"]], use.names = FALSE)
  }
  if (inherits(file_names, "live_error")) {
    return(file_names)
  }
  pattern <- entry[["resources"]][[resource]][["file_pattern"]]
  file_names <- file_names[grepl(pattern, file_names, perl = TRUE)]
  return(file_names)
}
