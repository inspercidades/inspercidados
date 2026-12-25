# inspercidados for Python

**inspercidados** gives Python users direct access to datasets from Insper Cidades, hosted on [Insper Dataverse](https://dataverse.datascience.insper.edu.br). Insper Cidades is a multidisciplinary research center at Insper. The package finds, downloads, queries, and cites datasets, with the same function names as the [R package](https://inspercidades.github.io/inspercidados/).

## Installation

Python 3.11 or newer is required.

```bash
pip install "inspercidados[all] @ git+https://github.com/inspercidades/inspercidados#subdirectory=python"
```

`all` adds the optional packages. Each one can also be chosen alone.

| Extra | Adds | Needed for |
| --- | --- | --- |
| `spatial` | geopandas | Reading GeoPackage and GeoJSON files |
| `excel` | openpyxl | Reading Excel files and dictionary workbooks |
| `query` | duckdb | `query_dataset()` |

## Browse available datasets

`list_datasets()` returns a data frame with every dataset. The list is read from GitHub once per session, so new datasets appear without an update.

```python
import inspercidados as ic

ic.list_datasets()
ic.list_datasets("mobilidade", spatial=True)
```

A dataset can hold several resources, such as a table and the locations of its stations. `list_resources()` shows them, with their formats and years.

```python
ic.list_resources("qualidade_ar_mare")
```

## Download a dataset

`get_dataset()` returns a pandas data frame, or a GeoDataFrame for spatial files.

```python
ar = ic.get_dataset("qualidade_ar_mare")
pontos = ic.get_dataset("qualidade_ar_mare", resource="pontos", format="gpkg")
pemob = ic.get_dataset("pemob_anual", year=2023)
```

Set `docs=True` to also get the documentation. It is the dictionary workbook when the dataset has one, and the Dataverse metadata otherwise. A dataset read from GitHub without a workbook has `None`.

```python
out = ic.get_dataset("mortalidade_sp", resource="recorte_2019", docs=True)
out["data"]
out["docs"]
```

`get_dataverse()` downloads from any deposit on Insper Dataverse, given its DOI or its page URL.

```python
ic.get_dataverse("10.60873/FK2/YWXLQS", files=True)
```

Insper Dataverse is sometimes offline. Some datasets have a backup copy on GitHub, which `get_dataset()` and `query_dataset()` then read with a warning.

## Query a large dataset

`query_dataset()` opens a parquet dataset with [DuckDB](https://duckdb.org) and reads only what the query needs. Call `.df()` to get a data frame.

```python
sinistros = ic.query_dataset("sinistros_sp")
sinistros.query("t", "SELECT count(*) AS n FROM t").df()
```

Two queries can be joined, because they share one connection. Refer to the second one by the name of its variable.

```python
idades = ic.query_dataset("mortalidade_sp", resource="recorte_2019")
total = ic.query_dataset("mortalidade_sp", resource="recorte_2019_geral")
sql = """
  SELECT ds_nome, sex, illness, idades.age_group, idades.obitos, total.obitos AS total
  FROM idades JOIN total USING (ds_nome, sex, illness)
"""
idades.query("idades", sql).df()
```

Geometry columns come back as WKB bytes, called `geom` or `geometry` depending on the dataset. Convert them with geopandas, and set the coordinate reference system yourself.

```python
import geopandas

areas = ic.query_dataset("areas_coleta_mare").df()
geometry = geopandas.GeoSeries.from_wkb(areas.pop("geom").map(bytes), crs=4674)
areas = geopandas.GeoDataFrame(areas, geometry=geometry)
```

## Cite a dataset

```python
print(ic.cite_dataset("pemob_anual"))
print(ic.cite_dataset("pemob_anual", format="bibtex"))
print(ic.cite_dataset("pemob_anual", format="ris"))
```

## Explore the study behind a dataset

`list_projects()` lists the studies. `open_project()` prints one of them with its datasets and opens its repository.

```python
ic.list_projects()
ic.open_project("faixa_azul")
```

## Differences from the R package

- `.rds` files are not supported. Every dataset that has one also has another format.
- `cite_dataset()` returns the citation without printing it.
- The geometry column of a GeoDataFrame is always called `geometry`.
