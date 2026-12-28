# Metadata extraction is covered by the live test in test-live-download.R,
# which checks the real shape returned by dataverse::get_dataset().

test_that("citation formatters produce stable output", {
  authors <- "Oike, Vinicius; Insper Cidades"
  doi <- "10.60873/FK2/TOXCRF"

  expect_snapshot({
    cat(format_text(authors, "2025", "Base de Teste", doi_to_url(doi)))
    cat(format_bibtex(authors, "2025", "Base de Teste", doi))
    cat(format_ris(authors, "2025", "Base de Teste", doi_to_url(doi)))
  })
})

test_that("BibTeX separates authors with and", {
  authors <- "Oike, Vinicius; Insper Cidades;Souza, Ana"

  out <- format_bibtex(authors, "2025", "Base", "10.60873/FK2/TOXCRF")

  expect_match(
    out,
    "author    = {Oike, Vinicius and Insper Cidades and Souza, Ana}",
    fixed = TRUE
  )
  expect_match(out, "@dataset{Oike2025,", fixed = TRUE)
})
