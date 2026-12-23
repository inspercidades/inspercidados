# Daily check of Insper Dataverse, run from this Mac by launchd.
#
# GitHub runners cannot do this: the load balancer answers them with 403 even
# when Dataverse is up. Each run records whether the server answers and, when
# it does, the download counts. The history shows how much of a shortfall in
# downloads coincides with an outage.
#
#   Rscript data-raw/dataverse_monitor.R install    # copy, schedule daily 10:00
#   Rscript data-raw/dataverse_monitor.R uninstall  # unschedule, keep the data
#   Rscript data-raw/dataverse_monitor.R run        # check once now
#   Rscript data-raw/dataverse_monitor.R report     # downtime and downloads
#
# Data: ~/.local/share/dataverse-monitor/{status,downloads}.csv
# After editing this file, run `install` again to update the scheduled copy.

monitor_dir <- path.expand("~/.local/share/dataverse-monitor")
monitor_label <- "br.insper.cidados.dataverse-monitor"
monitor_server <- "https://dataverse.datascience.insper.edu.br"
backup_repo <- "inspercidades/data-releases"
registry_url <- paste0(
  "https://raw.githubusercontent.com/inspercidades/inspercidados/main/inst/",
  "datasets.json"
)

# Status ----------------------------------------------------------------------

# HTTP status and body of a GET request. The status is NA when nothing answers.
http_get <- function(url, timeout = 20) {
  handle <- curl::new_handle(timeout = timeout, connecttimeout = timeout)
  tryCatch(
    {
      res <- curl::curl_fetch_memory(url, handle = handle)
      list(code = res$status_code, body = rawToChar(res$content))
    },
    error = function(e) list(code = NA_integer_, body = "")
  )
}

# "blocked" means the load balancer refused this client, which says nothing
# about the server. "unknown" means this Mac had no internet.
classify_status <- function(code, internet) {
  if (is.na(code)) {
    return(if (internet) "offline" else "unknown")
  }
  if (code == 200) {
    return("online")
  }
  if (code %in% c(401, 403, 429)) {
    return("blocked")
  }
  return("offline")
}

# Tries again before reporting a problem, so a brief glitch or a Mac that has
# just woken up is not recorded as an outage.
check_server <- function(attempts = 3, wait = 30) {
  for (attempt in seq_len(attempts)) {
    code <- http_get(paste0(monitor_server, "/api/info/version"))$code
    if (identical(as.integer(code), 200L)) {
      break
    }
    if (attempt < attempts) {
      Sys.sleep(wait)
    }
  }
  internet <- !is.na(code) || !is.na(http_get("https://api.github.com")$code)
  return(list(code = code, status = classify_status(code, internet)))
}

# Download counts -------------------------------------------------------------

active_dois <- function() {
  registry <- jsonlite::fromJSON(
    http_get(registry_url)$body,
    simplifyVector = FALSE
  )$datasets
  active <- Filter(function(x) identical(x$status, "active"), registry)
  return(unique(vapply(active, function(x) x$doi, character(1))))
}

# Cumulative downloads per dataset. A file's own DOI starts with the DOI of its
# dataset, which also finds files removed from the latest version. Files
# without a DOI are matched by id. Dataverse may cache these metrics for days.
dataverse_downloads <- function(dois, server = monitor_server) {
  res <- http_get(paste0(server, "/api/info/metrics/filedownloads"), 60)
  if (!identical(as.integer(res$code), 200L)) {
    stop("Dataverse metrics returned HTTP ", res$code)
  }
  counts <- utils::read.csv(text = res$body)
  rows <- lapply(dois, function(doi) {
    url <- paste0(
      server,
      "/api/datasets/:persistentId/versions/:latest-published/files",
      "?persistentId=doi:",
      doi
    )
    files <- http_get(url, 60)
    if (!identical(as.integer(files$code), 200L)) {
      return(NULL)
    }
    data <- jsonlite::fromJSON(files$body, simplifyVector = FALSE)$data
    ids <- vapply(data, function(x) x$dataFile$id, numeric(1))
    own <- counts$id %in%
      ids |
      startsWith(as.character(counts$pid), paste0("doi:", doi, "/"))
    downloads <- sum(counts$count[own])
    return(data.frame(source = "dataverse", id = doi, downloads = downloads))
  })
  return(do.call(rbind, rows))
}

# Cumulative downloads of the data files in each GitHub release.
github_downloads <- function(repo = backup_repo) {
  res <- http_get(paste0("https://api.github.com/repos/", repo, "/releases"))
  if (!identical(as.integer(res$code), 200L)) {
    stop("GitHub returned HTTP ", res$code)
  }
  releases <- jsonlite::fromJSON(res$body, simplifyVector = FALSE)
  rows <- lapply(releases, function(release) {
    assets <- Filter(function(x) x$name != "manifest.csv", release$assets)
    downloads <- sum(vapply(assets, function(x) x$download_count, numeric(1)))
    return(data.frame(
      source = "github",
      id = release$tag_name,
      downloads = downloads
    ))
  })
  return(do.call(rbind, rows))
}

# Storage and alerts ----------------------------------------------------------

append_csv <- function(rows, path) {
  new <- !file.exists(path)
  utils::write.table(
    rows,
    path,
    sep = ",",
    row.names = FALSE,
    col.names = new,
    append = !new,
    na = ""
  )
}

read_status <- function(path) {
  if (!file.exists(path)) {
    return(NULL)
  }
  return(utils::read.csv(path, colClasses = c(time = "character")))
}

# Alerts only when a conclusive status differs from the last conclusive one.
status_changed <- function(status, history) {
  conclusive <- c("online", "offline")
  last <- utils::tail(history$status[history$status %in% conclusive], 1)
  return(status %in% conclusive && length(last) == 1 && status != last)
}

notify <- function(text) {
  script <- sprintf(
    'display notification "%s" with title "Insper Dataverse"',
    text
  )
  system2("osascript", c("-e", shQuote(script)))
}

run_monitor <- function(dir = monitor_dir) {
  dir.create(dir, recursive = TRUE, showWarnings = FALSE)
  status_path <- file.path(dir, "status.csv")
  history <- read_status(status_path)
  check <- check_server()
  append_csv(
    data.frame(
      time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
      status = check$status,
      http_code = check$code,
      note = ""
    ),
    status_path
  )
  if (status_changed(check$status, history)) {
    notify(paste("Dataverse is now", check$status))
  }
  cli::cli_inform("{Sys.time()}: {check$status} (HTTP {check$code})")

  save_counts <- function(read) {
    tryCatch(
      {
        rows <- read()
        if (!is.null(rows)) {
          rows <- cbind(date = format(Sys.Date()), rows)
          append_csv(rows, file.path(dir, "downloads.csv"))
        }
      },
      error = function(e) cli::cli_warn("No counts: {conditionMessage(e)}")
    )
  }
  save_counts(github_downloads)
  if (check$status == "online") {
    save_counts(function() dataverse_downloads(active_dois()))
  }
  return(invisible(check$status))
}

# Report ----------------------------------------------------------------------

# One row per month. A day counts as offline when no check that day found the
# server online. Days with no conclusive check are left out.
summarise_status <- function(history) {
  history <- history[history$status %in% c("online", "offline"), ]
  online <- tapply(
    history$status == "online",
    substr(history$time, 1, 10),
    any
  )
  month <- substr(names(online), 1, 7)
  return(data.frame(
    month = sort(unique(month)),
    days_checked = as.vector(tapply(online, month, length)),
    days_offline = as.vector(tapply(!online, month, sum))
  ))
}

# Downloads gained in each month, from the cumulative counts. Each id starts
# at its first record, so earlier downloads are not credited to any month.
summarise_downloads <- function(downloads) {
  # A second run on the same day replaces the first.
  key <- paste(downloads$source, downloads$id, downloads$date)
  downloads <- downloads[!duplicated(key, fromLast = TRUE), ]
  downloads <- downloads[order(downloads$date), ]
  group <- paste(downloads$source, downloads$id)
  downloads$gain <- stats::ave(
    as.numeric(downloads$downloads),
    group,
    FUN = function(x) c(0, diff(x))
  )
  downloads$month <- substr(downloads$date, 1, 7)
  return(stats::aggregate(gain ~ month + source, downloads, sum))
}

report_monitor <- function(dir = monitor_dir) {
  history <- read_status(file.path(dir, "status.csv"))
  if (is.null(history)) {
    cli::cli_abort("No checks recorded in {.path {dir}} yet.")
  }
  cli::cli_h2("Days offline")
  print(summarise_status(history), row.names = FALSE)
  downloads_path <- file.path(dir, "downloads.csv")
  if (file.exists(downloads_path)) {
    cli::cli_h2("Downloads gained")
    gains <- summarise_downloads(utils::read.csv(downloads_path))
    print(gains, row.names = FALSE)
  }
  return(invisible(NULL))
}

# Schedule --------------------------------------------------------------------

plist_path <- function() {
  return(path.expand(
    file.path("~/Library/LaunchAgents", paste0(monitor_label, ".plist"))
  ))
}

unload_monitor <- function() {
  target <- paste0("gui/", system2("id", "-u", stdout = TRUE))
  suppressWarnings(system2(
    "launchctl",
    c("bootout", file.path(target, monitor_label)),
    stdout = FALSE,
    stderr = FALSE
  ))
  return(target)
}

# launchd runs a missed job when the Mac wakes up.
install_monitor <- function(script) {
  dir.create(monitor_dir, recursive = TRUE, showWarnings = FALSE)
  copy <- file.path(monitor_dir, "monitor.R")
  file.copy(script, copy, overwrite = TRUE)
  log <- file.path(monitor_dir, "monitor.log")
  xml <- c(
    '<?xml version="1.0" encoding="UTF-8"?>',
    paste0(
      '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" ',
      '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">'
    ),
    '<plist version="1.0"><dict>',
    paste0("<key>Label</key><string>", monitor_label, "</string>"),
    "<key>ProgramArguments</key><array>",
    paste0(
      "<string>",
      c(file.path(R.home("bin"), "Rscript"), copy, "run"),
      "</string>"
    ),
    "</array>",
    "<key>StartCalendarInterval</key><dict>",
    "<key>Hour</key><integer>10</integer>",
    "<key>Minute</key><integer>0</integer></dict>",
    paste0("<key>StandardOutPath</key><string>", log, "</string>"),
    paste0("<key>StandardErrorPath</key><string>", log, "</string>"),
    "</dict></plist>"
  )
  target <- unload_monitor()
  writeLines(xml, plist_path())
  if (system2("launchctl", c("bootstrap", target, plist_path())) != 0) {
    cli::cli_abort("launchctl could not load {.path {plist_path()}}.")
  }
  cli::cli_alert_success(
    "Scheduled daily at 10:00. Data: {.path {monitor_dir}}"
  )
}

uninstall_monitor <- function() {
  unload_monitor()
  unlink(plist_path())
  cli::cli_alert_success(
    "Unscheduled. The data stays in {.path {monitor_dir}}."
  )
}

if (sys.nframe() == 0) {
  args <- commandArgs(trailingOnly = TRUE)
  script <- sub(
    "^--file=",
    "",
    grep("^--file=", commandArgs(), value = TRUE)
  )
  switch(
    if (length(args) == 0) "" else args[[1]],
    run = run_monitor(),
    report = report_monitor(),
    install = install_monitor(script),
    uninstall = uninstall_monitor(),
    cli::cli_abort("Use one of: run, report, install, uninstall.")
  )
}
