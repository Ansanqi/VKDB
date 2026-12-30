# VKDB

**VKDB website** | [https://vkdb.splicedb.net/](https://vkdb.splicedb.net/)

**Virtual Knockout Database for exploring gene perturbations across cell types and disease states**

VKDB brings together public single-cell perturbation datasets and precomputed virtual knockout predictions. Use the **Data Catalog** to find and download datasets by cell type, target gene or disease. In the **Virtual KO Explorer**, select a dataset and a knockout target to see which downstream genes are predicted to increase or decrease in expression and how many models support each direction.

## Overview

[![VKDB coverage, data curation workflow, web architecture and example searches in the Data Catalog and Virtual KO Explorer](overview.png)](overview.png)

**a–b** Coverage of experimental annotations and virtual knockout tasks. **c–d** Data curation and the web architecture used in the study. **e–f** Example searches for downloadable datasets and predicted responses to an *ALCAM* knockout.

The release described in the manuscript includes **54 datasets** and **17,703 dataset–target associations** in the Data Catalog. The Virtual KO Explorer covers **9,483 knockout tasks** across **15 datasets** and **5,198 distinct target genes**. Each task pairs one dataset with one knockout target.

[Open VKDB](https://vkdb.splicedb.net/) · [Run the local demo](#run-the-local-demo) · [Explore the HyperVK model](https://github.com/Ansanqi/HyperVK)

## Run the local demo

Use Python 3.12. Open a terminal in a fresh copy of the repository alongside `manage.py`. If you have a source ZIP, extract it first.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe initialize.py --demo
.\.venv\Scripts\python.exe check_demo.py
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --insecure
```

**Linux or macOS**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python initialize.py --demo
python check_demo.py
python manage.py runserver 127.0.0.1:8000 --insecure
```

Open the [catalog](http://127.0.0.1:8000/data/), search for `DEMO1` and select `DEMO_K562`. Download the four-cell H5AD file. In the [prediction explorer](http://127.0.0.1:8000/predictions/?dataset_name=DEMO_K562&target_gene=DEMO1), look for `RESP_A` and `RESP_B` and download the top-gene CSV. All three gene labels and all values in this example are synthetic. The local flag `--insecure` lets Django serve static files with debug pages disabled. Keep this server on loopback.

### What initialization does

[initialize.py](initialize.py) creates a private local `.env` on first use, checks settings, applies migrations and collects static assets. Demo mode uses `data/demo/demo.sqlite3` and builds a small H5AD file, inventory, metadata manifest, prediction metrics and response CSV under `data/demo/`. It indexes the dataset, runs the prediction importer in rollback mode, then imports the records. Running the same demo command again refreshes its example files and updates the same rows. [check_demo.py](check_demo.py) checks nine page and download requests, the gene index, and both stylesheets. Success ends with `All demo checks passed.`

### Initialize an empty installation

In a separate clean checkout, install the dependencies as above, activate the environment and run

```bash
python initialize.py
python manage.py check
python manage.py createsuperuser
```

The last command is optional. The defaults are `db.sqlite3`, `data/virtual_ko/` and `staticfiles/`. See [.env.example](.env.example) for overrides. Process variables take precedence over the local `.env`. Use absolute paths for external files. Keep credentials and databases outside version control. For a fresh demo, use a new checkout without preset VKDB settings.

## Load study data and deploy

See the [deployment guide](DEPLOYMENT.md) for a complete Ubuntu example with Gunicorn, systemd, Caddy, HTTPS, SQLite, data import, health checks and backups. The [input formats](DEPLOYMENT.md#4-load-the-catalog-and-predictions) also apply to local installations. Study files and the live database are distributed separately.

| Path | Purpose |
| --- | --- |
| `config/` | Django configuration and URL routing |
| `datasets/` | Catalog, gene indexing, metadata, templates and migrations |
| `predictions/` | Model output import, explorer, downloads and migrations |
| `deploy/` | Service, environment template, administrative wrapper and reverse proxy |

## License

The [MIT License](LICENSE) covers original VKDB source code. Dataset providers retain the rights to their data. Third-party packages and assets retain their respective licenses.
