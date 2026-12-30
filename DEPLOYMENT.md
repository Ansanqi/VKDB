# Deploy VKDB on one Ubuntu host

This example uses Ubuntu 24.04, Python 3.12, SQLite, Gunicorn, systemd and Caddy. It serves a read-mostly catalog and prediction explorer. Caddy terminates HTTPS and serves collected assets. Gunicorn listens on loopback. Django reads the catalog from SQLite and streams files from disk.

Use a dedicated host with a DNS name you control. Replace `vkdb.example.org` with that name throughout. Point its DNS records at the server, allow incoming TCP ports 80 and 443 and keep port 8000 private. Start from the updated VKDB source directory. Use the same Bash session for the steps below. For a local walkthrough with sample data, see the [quick start](README.md#run-the-local-demo).

## 1. Install the application

On a new host, run the following from the directory containing `manage.py`. The service account can read the application and study files. It writes the database and collected assets during initialization.

```bash
sudo apt-get update
sudo apt-get install -y python3.12 python3.12-venv caddy rsync curl sqlite3
sudo useradd --system --user-group --home-dir /var/lib/vkdb --shell /usr/sbin/nologin vkdb
sudo install -d -m 0755 /opt/vkdb /srv/vkdb
sudo install -d -o vkdb -g vkdb -m 0750 /var/lib/vkdb
sudo install -d -o vkdb -g vkdb -m 0755 /srv/vkdb/staticfiles
sudo install -d -o root -g vkdb -m 0750 /etc/vkdb /srv/vkdb/data /srv/vkdb/data/virtual_ko
sudo rsync -a --chown=root:root --exclude='.git/' --exclude='.venv/' \
  --exclude='.env*' --exclude='*.sqlite3*' --exclude='data/' --exclude='staticfiles/' \
  --exclude='__pycache__/' ./ /opt/vkdb/
cd /opt/vkdb
sudo python3.12 -m venv .venv
sudo .venv/bin/python -m pip install -r requirements.txt
sudo .venv/bin/python -m pip check
```

## 2. Set a private environment

Set the host below. Run the generator once. Exclusive creation protects an existing key. The wrapper and systemd share the same root-managed settings. Use plain shell-safe values without spaces in this file. Keep the key stable across upgrades.

```bash
export VKDB_HOST=vkdb.example.org
sudo .venv/bin/python - "$VKDB_HOST" <<'PY'
import os, re, secrets, sys
from pathlib import Path
host = sys.argv[1]
if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
    raise SystemExit("Supply a DNS name only")
template = Path("deploy/vkdb.env.example").read_text()
content = template.replace("vkdb.example.org", host).replace(
    "REPLACE_WITH_A_RANDOM_SECRET", secrets.token_urlsafe(64))
os.umask(0o077)
with open("/etc/vkdb/vkdb.env", "x") as f:
    f.write(content)
PY
sudo chown root:vkdb /etc/vkdb/vkdb.env
sudo chmod 0640 /etc/vkdb/vkdb.env
```

| Setting | Example and purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | Generated on the server for Django signing |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated DNS names accepted by the application |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | HTTPS origins including the scheme |
| `VKDB_HTTPS` | `1` enables HTTPS redirects, secure cookies and trust in the local proxy's protocol header |
| `VKDB_DB_PATH` | `/var/lib/vkdb/db.sqlite3` for the persistent database |
| `VIRTUAL_KO_ROOT` | `/srv/vkdb/data/virtual_ko` for predictions and downloads |
| `VKDB_STATIC_ROOT` | `/srv/vkdb/staticfiles` for public CSS and assets |

## 3. Initialize the database

```bash
sudo -u vkdb sh deploy/manage initialize.py --production
sudo -u vkdb sh deploy/manage manage.py showmigrations
sudo -u vkdb sh deploy/manage manage.py check --deploy
```

Initialization runs system checks, applies migrations and collects static assets. The default HSTS policy covers this host for one hour. Django may report `security.W005` and `security.W021` because subdomain coverage and browser preload are off. Review domain ownership and HTTPS coverage before extending the policy. See the [Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/). If the admin site is needed, run `sudo -u vkdb sh deploy/manage manage.py createsuperuser` interactively.

## 4. Load the catalog and predictions

Skip this section for an empty site. A working set of synthetic input files can be inspected under `data/demo/` after a separate [local demo](README.md#run-the-local-demo). For local imports, replace `sudo -u vkdb sh deploy/manage` with `python` and adjust paths.

Place trusted, redistributable study files under `/srv/vkdb/data/`. Give the `vkdb` group read access to files and traversal access to their directories. Each catalog path becomes a public download. Review the inventory and observation previews for sensitive fields before importing. Keep the study directory separate from the public static directory.

```text
/srv/vkdb/data/
  inventory.csv
  studies/STUDY_A.h5ad
  virtual_ko/
    manifest/context_manifest.csv
    metrics/prediction_metrics.csv
    predictions/STUDY_A/GENE_A/HGNN_diff/
      metrics.json
      top_changed_genes.csv
```

Example `inventory.csv`. Use absolute paths on the deployment host. The first three columns are required. The indexer reads the H5AD observation labels, including `target_gene`.

```csv
name,cell_type,file_path,target_gene,data_category,data_dimension,description
STUDY_A,K562,/srv/vkdb/data/studies/STUDY_A.h5ad,GENE_A,gene_perturbation,4 x 3,Illustrative study
```

Example `manifest/context_manifest.csv`

```csv
dataset,context_type,context_name,cell_type
STUDY_A,cell_line,K562 example,K562
```

Example `metrics/prediction_metrics.csv`. The dataset, target and model key identify each result directory. Supply the matching JSON file for the metrics download.

```csv
dataset,target_gene,model_key,model_display_name,status
STUDY_A,GENE_A,HGNN_diff,HGNN-Diff,success
```

Example `top_changed_genes.csv`. Each row records a response gene and its signed expression change. The importer skips predictions without top-gene rows.

```csv
response_gene,delta,rank
RESP_A,1.5,1
RESP_B,-1.0,2
```

Run the indexer, review the dry-run counts, then import. The dry run rolls back prediction database changes. Confirm that indexing reports zero failures and that the import reports the expected number of completed predictions.

```bash
sudo -u vkdb sh deploy/manage manage.py import_inventory --csv /srv/vkdb/data/inventory.csv
sudo -u vkdb sh deploy/manage manage.py prepare_dataset_index --obs-table-dir /var/lib/vkdb/obs_tables
sudo -u vkdb sh deploy/manage manage.py import_virtual_ko_results --dry-run
sudo -u vkdb sh deploy/manage manage.py import_virtual_ko_results
```

For the curated VKDB collection, review the bundled annotations before applying the optional commands `seed_catalog_biological_metadata`, `normalize_catalog_cell_types` and `sync_virtual_ko_contexts` in that order. Rerun imports after moving the source files so stored absolute paths point to the new location.

## 5. Start Gunicorn and Caddy

The [service unit](deploy/vkdb.service) uses one worker with four threads. The [Caddyfile](deploy/Caddyfile) handles HTTPS and forwards application traffic to the loopback listener. The commands below assume a dedicated host with the default Caddy configuration. On a shared proxy, merge the site block into the existing configuration.

```bash
sudo install -m 0644 deploy/vkdb.service /etc/systemd/system/vkdb.service
sudo systemctl daemon-reload
sudo systemctl enable --now vkdb
sudo systemctl status vkdb --no-pager
curl -fsS -o /dev/null -w '%{http_code}\n' -H "Host: $VKDB_HOST" \
  -H 'X-Forwarded-Proto: https' http://127.0.0.1:8000/
sudo cp -n /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-vkdb
sed "s/vkdb.example.org/$VKDB_HOST/g" deploy/Caddyfile | sudo tee /etc/caddy/Caddyfile.vkdb >/dev/null
sudo caddy validate --config /etc/caddy/Caddyfile.vkdb --adapter caddyfile
sudo install -m 0644 /etc/caddy/Caddyfile.vkdb /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
```

The loopback request should return 200. Caddy obtains a certificate once DNS and the public ports are ready. See the [Caddy reverse proxy guide](https://caddyserver.com/docs/quick-starts/reverse-proxy).

## 6. Verify and maintain

```bash
curl -I "http://$VKDB_HOST/"
for path in / /data/ /predictions/ /help/ /static/datasets/styles.css /static/predictions/explorer.css
do
  curl -fsS -o /dev/null -w '%{http_code} %{url_effective}\n' "https://$VKDB_HOST$path"
done
sudo journalctl -u vkdb -u caddy -n 60 --no-pager
```

HTTP should redirect to HTTPS. Each HTTPS check should return 200. Search for an imported target and try the H5AD and top-gene downloads. A 400 usually points to host configuration. For a 502, check Gunicorn and the loopback request. For missing CSS, check `collectstatic` and Caddy read permissions. For a missing download, check stored paths, the configured root and file permissions.

Before an upgrade, back up SQLite to a private location. Archive the matching source release, study files, prediction files and private environment separately.

```bash
sudo install -d -m 0700 /var/backups/vkdb
sudo sqlite3 /var/lib/vkdb/db.sqlite3 ".backup '/var/backups/vkdb/vkdb-$(date +%Y%m%d-%H%M%S).sqlite3'"
```

For a maintenance window, stop `vkdb`, install the updated source and requirements, rerun `initialize.py --production`, start `vkdb` and repeat the checks. For rollback, stop the service and restore the matching database backup, code, environment and data paths together. Collect static assets again before restarting.
