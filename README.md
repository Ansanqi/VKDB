# VKDB web server

VKDB is a Django web application with a dataset catalog and a virtual knockout prediction explorer. This repository contains the application code, database schema migrations, import commands, templates, and static assets.

## Requirements

Python 3.12 is the version recorded in the original project environment. Install the packages listed in `requirements.txt`:

```bash
python -m venv .venv
python -m pip install -r requirements.txt
```

Activate the environment before running `manage.py`. Set `DJANGO_SECRET_KEY` in the process environment. Set `VIRTUAL_KO_ROOT` to the directory containing the prediction `manifest/`, `metrics/`, and `predictions/` folders. `.env.example` documents these variables; Django does not load that file automatically.

## Initialize the database

```bash
python manage.py migrate
```

The SQLite database and study files are distributed separately from this source repository. The catalog import command accepts an inventory CSV containing at least `name`, `cell_type`, and `file_path` columns. The inventory may also contain `target_gene`, `data_category`, `data_dimension`, `description`, `file_size`, and `obs_preview_path`. Point `file_path` to an available local study file.

```bash
python manage.py import_inventory --csv /path/to/inventory.csv
python manage.py seed_catalog_biological_metadata
python manage.py normalize_catalog_cell_types
python manage.py prepare_dataset_index --obs-table-dir /path/to/obs_tables
```

To validate and import virtual knockout results:

```bash
python manage.py import_virtual_ko_results --root /path/to/virtual_ko_database --dry-run
python manage.py import_virtual_ko_results --root /path/to/virtual_ko_database
python manage.py sync_virtual_ko_contexts
```

The importer reads the prediction manifests and metrics; the download links use files under `VIRTUAL_KO_ROOT`. Paths stored in the catalog are local to the installation, so rerun imports when moving the data to a new host.

## Run

```bash
python manage.py check
python manage.py runserver 127.0.0.1:8000 --insecure
```

The local catalog is at `/data/`, and the prediction explorer is at `/predictions/`. `--insecure` only serves static assets during a local `DEBUG=False` run. For deployment, serve static files from `staticfiles/` after `python manage.py collectstatic` and configure the host, TLS proxy, and process manager for the target server.

## Repository layout

```text
config/          Active Django project settings and URL routing
datasets/        Catalog models, views, templates, static assets, migrations, import commands
predictions/     Virtual KO models, views, templates, static assets, migrations, import commands
manage.py        Django command entry point
```

The model-training code and the large GEO/virtual knockout data are separate from this web application. No production database, credentials, generated static collection, or historical installer scripts are included.
