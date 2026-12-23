# Deposit and catalog TODO

Backlog for the datasets the package serves. The package reads Insper's
Dataverse, but the deposits are uploaded by other people, so some items wait on
a push we do not control. Work through the checklist and delete items as they
land.

## Waiting on a Dataverse deposit

### `mortalidade_sp` (10.60873/FK2/CDXI9B)

Version 5.0 publishes only `distritos_sp.*`, `README.txt`, and
`Documentacao.tab`. The ten table resources (`serie_temporal*`,
`recorte_2019*`, `tendencia_risco*`, `materna_*`) are served meanwhile from the
GitHub release `inspercidades/data-releases@mortalidade-sp-2026-12-19`.

- [ ] Wait for the four table families in the deposit:
  `serie_temporal_distrito/`, `recorte_2019/`, `tendencia_risco_relativo/`,
  and `mortalidade_materna/`
- [ ] Check the deposited file names. Release assets flatten folders with `__`
  (`mortalidade_materna__causa_obito.csv` is
  `mortalidade_materna/causa_obito.csv` in the release's `manifest.csv`), and
  Dataverse may publish the bare basenames. Update `file_pattern` in
  `data-raw/resources.csv` to match.
- [ ] Clear `release_tag` for these rows and rebuild the registry

### `alvaras_sp` and `itbi_sp` (coordinate-free versions, new DOIs)

The current deposits (`10.60873/FK2/FPCIDI`, `10.60873/FK2/AOLEOI`) are no
longer public, so both aliases fail. `data-raw/stage_restricted.R` writes
coordinate-free copies to `dataverse/sp-alvaras-3/` and `dataverse/sp-itbi-2/`
on OneDrive. `alvaras_sp_2004_2021` stays as it is.

- [ ] Confirm the columns to drop with the dataset owners (SQL, address, CEP)
- [ ] Edit both `Metadados` files: the description still says "georreferenciada"
- [ ] Deposit both folders under new DOIs
- [ ] In the sheet, mark the old rows "Arquivado" and add rows with the new
      DOIs under the same aliases, then rebuild the registry

### `geoses_sp` (10.60873/FK2/7IXFPX)

The live tests of 2026-12-07 found no public version of this deposit
("Dataset version :latest of dataset 358 not found"), so the alias fails.
DataCite still lists version 5.0 with 11 files, updated on 2026-10-16.

- [ ] Ask CDIA whether the deposit was withdrawn, replaced, or left unpublished
- [ ] If it returns, rerun the live tests. If it was replaced, update the DOI in
      the sheet. If it was withdrawn, add the alias to `data-raw/retired.csv`.
      Rebuild the registry in the last two cases.

### Backup copies

`backup-2026-12-23` covers the files whose MD5 matched the published version.

- [ ] Decide with the dataset owners whether `iptu_sp` and
      `alvaras_sp_2004_2021` can be copied to GitHub. They carry parcel
      identifiers, and Alvarás also carries addresses.
- [ ] When Dataverse returns, back up the published files of
      `censo_setores_sp`, `mortalidade_sp` (gpkg and parquet), the PEMOB
      aliases, and the Motiva aliases. Confirm with ONMS that PEMOB and Motiva
      can be copied.

## Catalog changes

The Google Sheet drives the registry through `data-raw/build_registry.R`. Make
the edit in the sheet, then rebuild.

- [ ] Add a `titulo_dataverse` column for the deposit title. Keep
      `titulo_da_base_de_dados` as the Portal Cidados title, since the two
      serve different readers and should not be forced to match.

## Repositories to build

These studies have no replication repository, so `open_project()` has nothing
to open. Build the repository, then add its URL and visibility to
`data-raw/projects.csv` and rebuild.

- [ ] `itbi` (Imposto sobre Transmissão de Bens Imóveis)
- [ ] `alvaras` (Alvarás de licenciamento de novas edificações)
- [ ] `mortalidade` (Indicadores de Mortalidade, São Paulo)
- [ ] `mare` (Ilhas de calor e qualidade do ar na Favela da Maré)
