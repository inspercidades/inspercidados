build_registry_path <- testthat::test_path(
  "..",
  "..",
  "data-raw",
  "build_registry.R"
)
testthat::skip_if_not(
  file.exists(build_registry_path),
  "data-raw scripts are not included in the source package"
)
suppressWarnings(source(build_registry_path))

new_catalog_row <- function() {
  return(data.frame(
    titulo_da_colecao = "Collection [2020-2024]",
    filtro_tema = "Mobilidade",
    filtro_regiao = "Brasil",
    filtro_acesso = "Disponível para download",
    palavra_chave_1 = "Mobilidade Urbana",
    palavra_chave_2 = "Transporte público",
    palavra_chave_3 = "SIMU",
    palavra_chave_4 = NA_character_,
    palavra_chave_5 = NA_character_,
    titulo_da_base_de_dados = "Dataset [2020-2024]",
    descricao_da_base_de_dados = "Dataset description.",
    link_da_base_de_dados_data_verse = paste0(
      "https://example.org/?persistentId=",
      "doi:10.60873/FK2/TEST"
    ),
    stringsAsFactors = FALSE
  ))
}

test_that("valid catalog rows pass validation", {
  catalog <- new_catalog_row()
  expect_no_error(validate_catalog(catalog))
  expect_equal(nrow(catalog_validation_issues(catalog)), 0L)
})

test_that("blank catalog rows are removed before validation", {
  catalog <- new_catalog_row()
  catalog[2, ] <- NA_character_
  expect_equal(nrow(drop_blank_catalog_rows(catalog)), 1L)
})

test_that("catalog schema errors name missing fields", {
  catalog <- new_catalog_row()
  catalog$filtro_tema <- NULL
  expect_snapshot(error = TRUE, validate_catalog_schema(catalog))
})

test_that("catalog validation collects manual input errors", {
  catalog <- new_catalog_row()
  catalog$filtro_tema <- "Transportes"
  catalog$palavra_chave_3 <- catalog$palavra_chave_1
  catalog$palavra_chave_2 <- NA_character_
  catalog$link_da_base_de_dados_data_verse <- NA_character_
  expect_snapshot(error = TRUE, validate_catalog(catalog))
})

test_that("secure-room entries may omit a DOI", {
  catalog <- new_catalog_row()
  catalog$filtro_acesso <- "Sala segura do Insper"
  catalog$link_da_base_de_dados_data_verse <- NA_character_
  expect_no_error(validate_catalog(catalog))
})

test_that("download entries without a DOI become unpublished", {
  catalog <- new_catalog_row()
  catalog$link_da_base_de_dados_data_verse <- NA_character_

  prepared <- prepare_catalog(catalog)

  expect_equal(prepared$access, "unpublished")
})

test_that("additional keyword columns count toward the maximum", {
  catalog <- new_catalog_row()
  catalog$palavra_chave_4 <- "Metrô"
  catalog$palavra_chave_5 <- "Fluxo"
  catalog$palavra_chave_6 <- "Demanda de passageiros"

  issues <- catalog_validation_issues(catalog)

  expect_equal(issues$field, "keywords")
  expect_match(issues$problem, "expected 3 to 5 keywords, found 6")
})

test_that("DOIs are extracted from persistent identifier links", {
  links <- c(
    "https://example.org/?persistentId=doi:10.60873/FK2/ABC123",
    "doi:10.60873/FK2/XYZ789",
    NA_character_
  )
  expect_equal(
    extract_doi(links),
    c("10.60873/FK2/ABC123", "10.60873/FK2/XYZ789", NA_character_)
  )
})

test_that("the catalog accepts the older Insper Alvarás DOI", {
  catalog <- new_catalog_row()
  catalog$link_da_base_de_dados_data_verse <- paste0(
    "https://example.org/?persistentId=",
    "doi:10.48808/FK2/7A3HSJ"
  )

  expect_no_error(validate_catalog(catalog))
  expect_equal(prepare_catalog(catalog)$doi, "10.48808/FK2/7A3HSJ")
})

test_that("effective extensions look through gzip compression", {
  expect_equal(
    file_ext_each(c("table.csv.gz", "shape.gpkg", "README")),
    c("csv", "gpkg", "")
  )
})

test_that("sheet aliases carry their resources when renamed", {
  catalog <- data.frame(alias = "novo", doi = "10.60873/FK2/TEST")
  aliases <- data.frame(
    doi = "10.60873/FK2/TEST",
    alias = "antigo",
    primary = TRUE,
    project = NA_character_,
    notes = NA_character_
  )
  resources <- data.frame(alias = "antigo", resource = "dados")

  out <- suppressWarnings(reconcile_aliases(catalog, aliases, resources))

  expect_equal(out$aliases$alias, "novo")
  expect_equal(out$resources$alias, "novo")
})

test_that("archived entries may link outside the served prefix", {
  catalog <- new_catalog_row()
  catalog$filtro_acesso <- "Arquivado"
  catalog$link_da_base_de_dados_data_verse <- paste0(
    "https://example.org/?persistentId=",
    "doi:10.48808/FK2/OLD"
  )
  expect_no_error(validate_catalog(catalog))
})

test_that("archived entries never reach the registry", {
  catalog <- rbind(new_catalog_row(), new_catalog_row())
  catalog$filtro_acesso[1] <- "Arquivado"
  catalog$link_da_base_de_dados_data_verse[1] <- "arquivado"
  catalog$link_da_base_de_dados_data_verse[2] <- NA_character_

  prepared <- suppressMessages(prepare_catalog(catalog))

  expect_equal(nrow(prepared), 1L)
  expect_equal(prepared$access, "unpublished")
  expect_equal(prepared$.sheet_row, 4L)
})

test_that("active entries may not share a DOI", {
  catalog <- rbind(new_catalog_row(), new_catalog_row())

  issues <- catalog_validation_issues(catalog)

  expect_equal(issues$row, 4L)
  expect_equal(issues$field, "link_da_base_de_dados_data_verse")
  expect_match(issues$problem, "same DOI as row 3")
})

test_that("an archived row may share a DOI with an active row", {
  catalog <- rbind(new_catalog_row(), new_catalog_row())
  catalog$filtro_acesso[1] <- "Arquivado"
  expect_no_error(validate_catalog(catalog))
})

test_that("written registries carry a schema version", {
  dir <- withr::local_tempdir()
  write_registry(
    list(alias = list(status = "active")),
    list(project = list(datasets = list("alias"))),
    dir = dir
  )

  datasets <- jsonlite::read_json(file.path(dir, "datasets.json"))
  projects <- jsonlite::read_json(file.path(dir, "projects.json"))
  expect_equal(
    datasets[["schema_version"]],
    asNamespace("inspercidados")$registry_schema_version
  )
  expect_named(datasets[["datasets"]], "alias")
  expect_named(projects[["projects"]], "project")
})

# Release bridge --------------------------------------------------------------

# build_registry.R is sourced into the global environment, so its network
# helpers are replaced there for the duration of one test.
local_global_bindings <- function(..., .env = parent.frame()) {
  values <- list(...)
  old <- mget(names(values), envir = globalenv(), ifnotfound = list(NULL))
  list2env(values, envir = globalenv())
  withr::defer(
    for (name in names(old)) {
      if (is.null(old[[name]])) {
        rm(list = name, envir = globalenv())
      } else {
        assign(name, old[[name]], envir = globalenv())
      }
    },
    envir = .env
  )
  return(invisible(NULL))
}

release_tag <- "mortalidade-sp-2026-12-19"

release_asset_names <- c(
  "Documentacao.xlsx",
  "README.txt",
  "manifest.csv",
  paste0("recorte_2019__2019.", c("csv", "parquet", "xlsx")),
  paste0("recorte_2019__geral_2019.", c("csv", "parquet", "xlsx")),
  paste0("serie_temporal_distrito__time_series.", c("csv", "parquet", "xlsx"))
)

new_release_inputs <- function(
  release_patterns = c(
    recorte_2019 = "^recorte_2019__2019[.]",
    serie_temporal = "^serie_temporal_distrito__time_series[.]"
  )
) {
  catalog <- suppressMessages(prepare_catalog(new_catalog_row()))
  aliases <- data.frame(
    doi = catalog$doi,
    alias = "mortalidade_sp",
    primary = TRUE,
    project = NA_character_,
    notes = NA_character_,
    stringsAsFactors = FALSE
  )
  n <- length(release_patterns)
  resources <- data.frame(
    alias = "mortalidade_sp",
    resource = c("distritos", names(release_patterns)),
    title = c("Distritos", rep("Tabela", n)),
    file_pattern = c("^mortalidade_distritos[.]", unname(release_patterns)),
    default = c(TRUE, rep(FALSE, n)),
    documentation_pattern = NA_character_,
    release_tag = c(NA_character_, rep(release_tag, n)),
    stringsAsFactors = FALSE
  )
  retired <- data.frame(
    alias = character(),
    doi = character(),
    superseded_by = character(),
    reason = character()
  )
  return(list(
    catalog = catalog,
    aliases = aliases,
    resources = resources,
    retired = retired
  ))
}

dataverse_file_names <- c(
  "mortalidade_distritos.csv",
  "mortalidade_distritos.parquet",
  "Documentacao.xlsx"
)

build_release_registry <- function(inputs) {
  return(suppressMessages(build_dataset_registry(
    inputs$catalog,
    inputs$aliases,
    inputs$resources,
    inputs$retired
  )))
}

test_that("release resources are built from the release asset list", {
  calls <- list()
  local_global_bindings(
    dataverse_files = function(doi) dataverse_file_names,
    release_assets = function(...) {
      calls[[length(calls) + 1L]] <<- list(...)
      return(release_asset_names)
    }
  )

  entry <- build_release_registry(new_release_inputs())$mortalidade_sp
  recorte <- entry$resources$recorte_2019

  expect_true(any(vapply(calls, \(x) release_tag %in% unlist(x), logical(1))))
  expect_equal(recorte$formats, c("csv", "parquet", "xlsx"))
  expect_equal(recorte$years, "2019")
  expect_false(recorte$is_spatial)
  expect_false(recorte$default)
  expect_equal(recorte$release$repo, "inspercidades/data-releases")
  expect_equal(recorte$release$tag, release_tag)
  expect_setequal(
    unlist(recorte$release$files),
    c(
      paste0("recorte_2019__2019.", c("csv", "parquet", "xlsx")),
      "Documentacao.xlsx"
    )
  )
  expect_equal(entry$resources$serie_temporal$years, character())
  expect_equal(entry$formats, c("csv", "parquet", "xlsx"))
})

test_that("Dataverse resources ignore the release bridge", {
  inputs <- new_release_inputs()
  local_global_bindings(
    dataverse_files = function(doi) dataverse_file_names,
    release_assets = function(...) stop("GitHub must not be contacted")
  )
  inputs$resources <- inputs$resources[1, , drop = FALSE]

  distritos <- build_release_registry(inputs)$mortalidade_sp$resources$distritos

  expect_identical(
    distritos,
    list(
      title = "Distritos",
      file_pattern = "^mortalidade_distritos[.]",
      documentation_pattern = NULL,
      formats = c("csv", "parquet"),
      is_spatial = FALSE,
      years = character(),
      default = TRUE
    )
  )
})

test_that("a release resource does not change its Dataverse sibling", {
  local_global_bindings(
    dataverse_files = function(doi) dataverse_file_names,
    release_assets = function(...) release_asset_names
  )

  entry <- build_release_registry(new_release_inputs())$mortalidade_sp

  expect_null(entry$resources$distritos$release)
  expect_equal(entry$resources$distritos$formats, c("csv", "parquet"))
  expect_true(entry$resources$distritos$default)
})

test_that("a release resource that matches no asset aborts", {
  local_global_bindings(
    dataverse_files = function(doi) dataverse_file_names,
    release_assets = function(...) release_asset_names
  )
  inputs <- new_release_inputs(c(materna = "^mortalidade_materna__raca_cor[.]"))

  expect_error(build_release_registry(inputs), release_tag, fixed = TRUE)
})

test_that("a missing release aborts", {
  local_global_bindings(
    dataverse_files = function(doi) dataverse_file_names,
    release_assets = function(...) NULL
  )

  expect_error(
    build_release_registry(new_release_inputs()),
    release_tag,
    fixed = TRUE
  )
})

test_that("a release row keeps only the files its docs pattern names", {
  local_global_bindings(
    dataverse_files = function(doi) dataverse_file_names,
    release_assets = function(...) c(release_asset_names, "dict_recorte.xlsx")
  )
  inputs <- new_release_inputs(c(recorte_2019 = "^recorte_2019__2019[.]"))
  inputs$resources$documentation_pattern[2] <- "^dict_recorte"

  recorte <- build_release_registry(
    inputs
  )$mortalidade_sp$resources$recorte_2019

  expect_equal(recorte$documentation_pattern, "^dict_recorte")
  expect_setequal(
    unlist(recorte$release$files),
    c(
      paste0("recorte_2019__2019.", c("csv", "parquet", "xlsx")),
      "dict_recorte.xlsx"
    )
  )
})

test_that("release_assets() tells a missing release from a failed request", {
  skip_if_not_installed("curl")
  status <- 404L
  local_mocked_bindings(
    curl_fetch_memory = function(url, ...) {
      list(
        status_code = status,
        content = charToRaw('{"assets": [{"name": "a.csv"}]}')
      )
    },
    .package = "curl"
  )

  expect_null(release_assets("tag"))
  status <- 403L
  expect_error(release_assets("tag"), "403")
  status <- 200L
  expect_equal(release_assets("tag"), "a.csv")
})

new_backup_registry <- function() {
  resource <- list(title = "Dados", file_pattern = "^dados[.]", formats = "tab")
  return(list(example = list(resources = list(dados = resource))))
}

new_backup_resources <- function(tag = "backup-tag") {
  return(data.frame(
    alias = "example",
    resource = "dados",
    file_pattern = "^dados[.]",
    backup_tag = tag
  ))
}

test_that("add_backups() lists the backup files and keeps the resource", {
  local_global_bindings(
    release_assets = function(...) {
      c("dados.csv", "dados.parquet", "dados.zip", "outro.csv", "manifest.csv")
    }
  )
  registry <- new_backup_registry()

  out <- add_backups(registry, new_backup_resources())

  dados <- out$example$resources$dados
  expect_equal(
    dados$backup,
    list(
      repo = "inspercidades/data-releases",
      tag = "backup-tag",
      files = c("dados.csv", "dados.parquet")
    )
  )
  dados$backup <- NULL
  expect_equal(dados, registry$example$resources$dados)
})

test_that("add_backups() skips resources without a tag", {
  local_global_bindings(
    release_assets = function(...) stop("GitHub must not be contacted")
  )
  registry <- new_backup_registry()

  expect_equal(add_backups(registry, new_backup_resources(NA)), registry)
})

test_that("add_backups() aborts when the backup lacks the resource", {
  local_global_bindings(release_assets = function(...) "outro.csv")

  expect_error(
    add_backups(new_backup_registry(), new_backup_resources()),
    "backup-tag"
  )
})

test_that("add_backups() removes a backup whose tag was cleared", {
  local_global_bindings(release_assets = function(...) "dados.csv")
  registry <- new_backup_registry()
  with_copy <- add_backups(registry, new_backup_resources())

  expect_equal(add_backups(with_copy, new_backup_resources(NA)), registry)
})

test_that("add_backups() matches files with the registry's pattern", {
  local_global_bindings(release_assets = function(...) "renamed.csv")
  resources <- new_backup_resources()
  resources$file_pattern <- "^renamed[.]"

  expect_error(add_backups(new_backup_registry(), resources), "backup-tag")
})
