# On Linux, setup-r writes a profile to $HOME with the repository and the
# HTTPUserAgent that Posit Package Manager needs to serve binaries. Without
# them, every package is compiled from source. R-devel has no binaries, and
# changing its repository would only discard the packages CI has cached.
local({
  linux_release <- Sys.info()[["sysname"]] == "Linux" &&
    !grepl("development", R.version.string)
  if (linux_release && file.exists("~/.Rprofile")) {
    source("~/.Rprofile")
  } else {
    loadNamespace("utils")
    options(repos = c(
      RSPM = "https://packagemanager.posit.co/cran/latest",
      CRAN = "https://packagemanager.posit.co/cran/latest"
    ))
  }
})
