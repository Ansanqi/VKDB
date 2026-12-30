"""Initialize VKDB. Use --demo only in a fresh local checkout."""
import argparse
import csv
import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "data" / "demo"


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)


def create_demo(call, ko):
    import anndata as ad
    import numpy as np
    import pandas as pd
    from datasets.models import Dataset
    from predictions.models import VirtualKOTask

    if Dataset.objects.exclude(name="DEMO_K562").exists() or (
        VirtualKOTask.objects.exclude(dataset_name="DEMO_K562").exists()
    ):
        raise RuntimeError("Use a clean demo database.")
    matrix = ad.AnnData(
        X=np.array([[2, 1, 2], [1, 1, 3], [0, 2, 2], [0, 3, 1]], dtype=np.float32),
        obs=pd.DataFrame({"target_gene": ["control", "control", "DEMO1", "DEMO1"]},
                         index=["cell1", "cell2", "cell3", "cell4"]),
        var=pd.DataFrame(index=["DEMO1", "RESP_A", "RESP_B"]))
    h5ad = DEMO / "DEMO_K562.h5ad"
    matrix.write_h5ad(h5ad)
    inventory = DEMO / "inventory.csv"
    write_csv(inventory, [
        ["name", "cell_type", "file_path", "target_gene", "data_category",
         "data_dimension", "description", "file_size"],
        ["DEMO_K562", "K562", h5ad, "DEMO1", "gene_perturbation", "4 x 3",
         "Synthetic VKDB tutorial data", f"{h5ad.stat().st_size} bytes"]])
    write_csv(ko / "manifest/context_manifest.csv", [
        ["dataset", "context_type", "context_name", "cell_type"],
        ["DEMO_K562", "cell_line", "Synthetic example", "K562"]])
    write_csv(ko / "metrics/prediction_metrics.csv", [
        ["dataset", "target_gene", "model_key", "model_display_name", "status"],
        ["DEMO_K562", "DEMO1", "HGNN_diff", "HGNN-Diff (demo)", "success"]])
    folder = ko / "predictions/DEMO_K562/DEMO1/HGNN_diff"
    write_csv(folder / "top_changed_genes.csv", [
        ["response_gene", "delta", "rank"], ["RESP_A", 1.5, 1], ["RESP_B", -1, 2]])
    (folder / "metrics.json").write_text('{"synthetic": true}\n', encoding="utf-8")
    call("import_inventory", csv=str(inventory))
    call("prepare_dataset_index", obs_table_dir=str(DEMO / "obs_tables"))
    call("import_virtual_ko_results", root=str(ko), dry_run=True)
    call("import_virtual_ko_results", root=str(ko))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Seed an isolated local example")
    mode.add_argument("--production", action="store_true", help="Require existing HTTPS settings")
    args = parser.parse_args()
    os.chdir(ROOT)
    env = ROOT / ".env"
    if not args.production and not env.exists() and not os.environ.get("DJANGO_SECRET_KEY"):
        with os.fdopen(os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write("DJANGO_SECRET_KEY=" + secrets.token_urlsafe(64) + "\n")
            if args.demo:
                f.write("VKDB_DB_PATH=data/demo/demo.sqlite3\nVIRTUAL_KO_ROOT=data/demo/virtual_ko\n")
        print("Created a private local .env.")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from django.conf import settings
    from django.core.management import call_command as call
    db = Path(settings.DATABASES["default"]["NAME"]).resolve()
    ko = Path(settings.VIRTUAL_KO_ROOT).resolve()
    if args.demo:
        if (settings.HTTPS or db != DEMO / "demo.sqlite3" or ko != DEMO / "virtual_ko"
                or Path(settings.STATIC_ROOT).resolve() != ROOT / "staticfiles"):
            parser.error("Use --demo in a fresh checkout with no preset database or environment.")
        DEMO.mkdir(parents=True, exist_ok=True)
    if args.production != settings.HTTPS:
        parser.error("Use --production with VKDB_HTTPS=1 and local mode with VKDB_HTTPS=0.")
    call("check", deploy=args.production, fail_level="ERROR")
    call("migrate", interactive=False, verbosity=0)
    call("collectstatic", interactive=False, verbosity=0)
    if args.demo:
        create_demo(call, ko)
        print("Demo ready. Search for DEMO_K562 and DEMO1.")
    print("Database migrations and static collection complete.")


if __name__ == "__main__":
    main()
