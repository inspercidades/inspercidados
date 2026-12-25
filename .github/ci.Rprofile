# On Linux, setup-r writes a profile to $HOME with the repository and the
# HTTPUserAgent that Posit Package Manager needs to serve binaries. Without
# them, every package is compiled from source.
if (Sys.info()[["sysname"]] == "Linux" && file.exists("~/.Rprofile")) {
  source("~/.Rprofile")
} else {
  local({
    loadNamespace("utils")
    options(repos = c(
      RSPM = "https://packagemanager.posit.co/cran/latest",
      CRAN = "https://packagemanager.posit.co/cran/latest"
    ))
  })
}
