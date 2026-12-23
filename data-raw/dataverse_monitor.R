# Daily check of Insper Dataverse, run from this Mac by launchd.
#
# GitHub runners cannot do this: the load balancer answers them with 403 even
# when Dataverse is up. The report puts downtime next to the downloads of each
# month, because an outage explains part of a shortfall.
#
#   Rscript data-raw/dataverse_monitor.R install    # copy, schedule daily 10:00
#   Rscript data-raw/dataverse_monitor.R uninstall  # unschedule, keep the data
#   Rscript data-raw/dataverse_monitor.R run        # check once now
#   Rscript data-raw/dataverse_monitor.R report     # downtime and downloads
#
# Data in ~/.local/share/dataverse-monitor/:
#   status.csv     one row per check
#   dataverse.csv  downloads per month and deposit, replaced on each reading
#   github.csv     total downloads per GitHub release, one row per check
#   files.csv      which deposit each Dataverse file belongs to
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

# Status of one check from the HTTP codes of its attempts. Only a server error
# is an outage. "blocked" means the load balancer refused this client.
# "unreachable" means no answer, which can also be a network problem between
# this Mac and Insper. "unknown" means this Mac had no internet or the answer
# was unexpected.
classify_status <- function(codes, internet) {
  answers <- codes[!is.na(codes)]
  if (any(answers == 200)) {
    return("online")
  }
  if (any(answers >= 500)) {
    return("offline")
  }
  if (any(answers %in% c(401, 403, 429))) {
    return("blocked")
  }
  if (length(answers) == 0 && internet) {
    return("unreachable")
  }
  return("unknown")
}

# Tries again before reporting a problem, so a brief glitch or a Mac that has
# just woken up is not recorded as an outage.
check_server <- function(attempts = 3, wait = 30) {
  codes <- integer()
  for (attempt in seq_len(attempts)) {
    code <- http_get(paste0(monitor_server, "/api/info/version"))$code
    codes <- c(codes, as.integer(code))
    if (identical(as.integer(code), 200L)) {
      break
    }
    if (attempt < attempts) {
      Sys.sleep(wait)
    }
  }
  internet <- any(!is.na(codes)) ||
    !is.na(http_get("https://api.github.com")$code)
  status <- classify_status(codes, internet)
  # Keep the code that explains the status, not just the last one.
  explains <- vapply(codes, classify_status, "", internet = internet) == status
  return(list(code = codes[explains][1], status = status))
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

# Dataverse's own monthly history: cumulative downloads per file, repeated in
# months without downloads and kept for removed files. Dataverse may cache the
# current month for days.
read_metrics <- function(server = monitor_server) {
  res <- http_get(paste0(server, "/api/info/metrics/filedownloads/monthly"), 60)
  if (!identical(as.integer(res$code), 200L)) {
    stop("Dataverse metrics returned HTTP ", res$code)
  }
  metrics <- tryCatch(utils::read.csv(text = res$body), error = identity)
  if (!is_monthly_history(metrics)) {
    stop("Dataverse returned an invalid or incomplete metrics table")
  }
  return(metrics)
}

# A gap, a repeated month, or a falling count would credit downloads to the
# wrong month.
is_monthly_history <- function(metrics) {
  valid <- is.data.frame(metrics) &&
    all(c("date", "id", "pid", "count") %in% names(metrics)) &&
    nrow(metrics) > 0 &&
    is.numeric(metrics$id) &&
    is.numeric(metrics$count) &&
    !anyNA(metrics[c("date", "id", "count")]) &&
    all(grepl("^[0-9]{4}-(0[1-9]|1[0-2])$", metrics$date))
  if (!valid) {
    return(FALSE)
  }
  metrics <- metrics[order(metrics$id, metrics$date), ]
  year <- as.integer(substr(metrics$date, 1, 4))
  month <- year * 12L + as.integer(substr(metrics$date, 6, 7))
  same_file <- diff(metrics$id) == 0
  return(
    all(diff(month)[same_file] == 1) && all(diff(metrics$count)[same_file] >= 0)
  )
}

# Which deposit each file belongs to, added to what is already known. Ids come
# from every public version of a deposit. The file's own DOI, which starts
# with the DOI of its deposit, covers versions that are no longer public.
file_owners <- function(dois, known, metrics, server = monitor_server) {
  missing <- character()
  for (doi in dois) {
    url <- paste0(
      server,
      "/api/datasets/:persistentId/versions?persistentId=doi:",
      doi
    )
    res <- http_get(url, 60)
    ids <- tryCatch(
      {
        stopifnot(res$code == 200)
        versions <- jsonlite::fromJSON(res$body, simplifyVector = FALSE)$data
        as.numeric(unlist(lapply(versions, function(version) {
          lapply(version$files, function(file) file$dataFile$id)
        })))
      },
      error = function(e) numeric()
    )
    if (length(ids) == 0) {
      missing <- c(missing, doi)
    }
    by_doi <- startsWith(as.character(metrics$pid), paste0("doi:", doi, "/"))
    ids <- unique(c(ids, metrics$id[which(by_doi)]))
    if (length(ids) > 0) {
      known <- rbind(known, data.frame(id = ids, doi = doi))
    }
  }
  if (length(missing) > 0) {
    cli::cli_inform("No file list for {.val {missing}}.")
  }
  known <- known[!duplicated(known$id), ]
  known <- known[order(known$id), ]
  rownames(known) <- NULL
  return(known)
}

# Downloads per month and deposit from the cumulative counts per file.
monthly_gains <- function(metrics, owners) {
  metrics$doi <- owners$doi[match(metrics$id, owners$id)]
  metrics <- metrics[!is.na(metrics$doi), ]
  metrics <- metrics[order(metrics$id, metrics$date), ]
  metrics$downloads <- stats::ave(
    as.numeric(metrics$count),
    metrics$id,
    FUN = function(x) diff(c(0, x))
  )
  metrics$month <- metrics$date
  return(stats::aggregate(downloads ~ month + doi, metrics, sum))
}

# Total downloads of the data files in each GitHub release.
github_downloads <- function(repo = backup_repo) {
  res <- http_get(paste0("https://api.github.com/repos/", repo, "/releases"))
  if (!identical(as.integer(res$code), 200L)) {
    stop("GitHub returned HTTP ", res$code)
  }
  releases <- jsonlite::fromJSON(res$body, simplifyVector = FALSE)
  rows <- lapply(releases, function(release) {
    names <- vapply(release$assets, function(x) x$name, character(1))
    counts <- vapply(release$assets, function(x) x$download_count, numeric(1))
    is_data <- !grepl("^(manifest|readme|documenta|dict_)", tolower(names))
    return(data.frame(tag = release$tag_name, downloads = sum(counts[is_data])))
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

read_log <- function(path) {
  if (!file.exists(path)) {
    return(NULL)
  }
  return(utils::read.csv(path))
}

conclusive <- c("online", "offline", "unreachable")

# Alerts only when a conclusive status differs from the last conclusive one.
status_changed <- function(status, history) {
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
  history <- read_log(status_path)
  check <- check_server()
  now <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  append_csv(
    data.frame(
      time = now,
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

  # A failed reading is logged and leaves the earlier data in place.
  attempt <- function(expr) {
    tryCatch(expr, error = function(e) {
      cli::cli_inform("No counts: {conditionMessage(e)}")
    })
  }
  attempt({
    rows <- cbind(time = now, github_downloads())
    append_csv(rows, file.path(dir, "github.csv"))
  })
  if (check$status == "online") {
    attempt(save_dataverse(dir))
  }
  return(invisible(check$status))
}

save_dataverse <- function(dir) {
  metrics <- read_metrics()
  owners_path <- file.path(dir, "files.csv")
  owners <- file_owners(active_dois(), read_log(owners_path), metrics)
  gains <- monthly_gains(metrics, owners)
  utils::write.csv(owners, owners_path, row.names = FALSE)
  utils::write.csv(gains, file.path(dir, "dataverse.csv"), row.names = FALSE)
}

# Report ----------------------------------------------------------------------

# One row per month. A day takes the best status of its checks: online, then
# offline, then unreachable. Days with no conclusive check are left out.
summarise_status <- function(history) {
  history <- history[history$status %in% conclusive, ]
  day <- substr(history$time, 1, 10)
  best <- tapply(match(history$status, conclusive), day, min)
  month <- substr(names(best), 1, 7)
  count <- function(status) {
    as.vector(tapply(conclusive[best] %in% status, month, sum))
  }
  return(data.frame(
    month = sort(unique(month)),
    days_checked = count(conclusive),
    days_offline = count("offline"),
    days_unreachable = count("unreachable")
  ))
}

# Downtime, Dataverse downloads gained in the month, and the GitHub total at
# the last check of the month. A month without data stays empty.
monthly_report <- function(history, dataverse, github) {
  out <- summarise_status(history)
  gains <- data.frame(month = character(), dataverse_downloads = numeric())
  if (!is.null(dataverse) && nrow(dataverse) > 0) {
    gains <- stats::aggregate(downloads ~ month, dataverse, sum)
    names(gains)[2] <- "dataverse_downloads"
  }
  totals <- data.frame(month = character(), github_total = numeric())
  if (!is.null(github) && nrow(github) > 0) {
    github$month <- substr(github$time, 1, 7)
    last <- stats::ave(github$time, github$month, FUN = max)
    github <- github[github$time == last, ]
    totals <- stats::aggregate(downloads ~ month, github, sum)
    names(totals)[2] <- "github_total"
  }
  out <- merge(out, gains, by = "month", all = TRUE)
  return(merge(out, totals, by = "month", all = TRUE))
}

report_monitor <- function(dir = monitor_dir) {
  history <- read_log(file.path(dir, "status.csv"))
  if (is.null(history)) {
    cli::cli_abort("No checks recorded in {.path {dir}} yet.")
  }
  out <- monthly_report(
    history,
    read_log(file.path(dir, "dataverse.csv")),
    read_log(file.path(dir, "github.csv"))
  )
  print(out, row.names = FALSE)
  return(invisible(out))
}

# Schedule --------------------------------------------------------------------

plist_path <- function() {
  return(path.expand(
    file.path("~/Library/LaunchAgents", paste0(monitor_label, ".plist"))
  ))
}

# Unloads the job if it is loaded and returns the launchd domain.
unload_monitor <- function() {
  target <- paste0("gui/", system2("id", "-u", stdout = TRUE))
  service <- file.path(target, monitor_label)
  launchctl <- function(command) {
    system2("launchctl", c(command, service), stdout = FALSE, stderr = FALSE)
  }
  if (launchctl("print") == 0) {
    launchctl("bootout")
    if (launchctl("print") == 0) {
      cli::cli_abort("launchctl could not unload {.val {monitor_label}}.")
    }
  }
  return(target)
}

# launchd runs a missed job when the Mac wakes up.
install_monitor <- function(script) {
  dir.create(monitor_dir, recursive = TRUE, showWarnings = FALSE)
  copy <- file.path(monitor_dir, "monitor.R")
  if (!file.copy(script, copy, overwrite = TRUE)) {
    cli::cli_abort("Could not copy the script to {.path {copy}}.")
  }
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
  plist <- plist_path()
  launch_agents <- dirname(plist)
  dir.create(launch_agents, recursive = TRUE, showWarnings = FALSE)
  if (!dir.exists(launch_agents)) {
    cli::cli_abort("Could not create {.path {launch_agents}}.")
  }
  target <- unload_monitor()
  writeLines(xml, plist)
  if (system2("launchctl", c("bootstrap", target, plist)) != 0) {
    cli::cli_abort("launchctl could not load {.path {plist}}.")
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
