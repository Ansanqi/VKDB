from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from predictions.models import ModelPrediction, VirtualKOTask


MODEL_LABELS = {
    "GCN_diff": "GCN-diff",
    "HGNN_diff": "HGCN-diff",
    "HGCN_diff": "HGCN-diff",
    "HyperGAT_diff": "HGAT-diff",
    "HGAT_diff": "HGAT-diff",
}


def clean(value):
    if value is None:
        return None
    if isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    text = str(value).strip()
    if not text:
        return ""
    lowered = text.lower()
    if lowered in {"true", "yes"}:
        return True
    if lowered in {"false", "no"}:
        return False
    try:
        number = float(text)
    except ValueError:
        return text
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def clean_row(row):
    return {str(key).strip(): clean(value) for key, value in row.items() if key}


def read_csv(path):
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [clean_row(row) for row in csv.DictReader(handle)]


def first_existing(root, relative_paths):
    for relative_path in relative_paths:
        path = root / relative_path
        if path.is_file():
            return path
    return None


def dataset_name(row):
    value = row.get("dataset") or row.get("dataset_name") or row.get("name") or ""
    value = Path(str(value)).name
    for suffix in (".h5ad", ".h5", ".csv"):
        if value.lower().endswith(suffix):
            value = value[: -len(suffix)]
            break
    return value


def target_gene(row):
    return str(row.get("target_gene") or row.get("gene") or "").strip()


def model_name(row):
    return str(
        row.get("model_key")
        or row.get("model")
        or row.get("model_name")
        or ""
    ).strip()


def model_label(key, row):
    return str(row.get("model_display_name") or MODEL_LABELS.get(key, key)).strip()


def existing_fields(model):
    return {field.name for field in model._meta.fields}


def keep_fields(values, allowed):
    return {key: value for key, value in values.items() if key in allowed}


def metadata_rows(root):
    paths = [
        "manifest/context_manifest.csv",
        "manifest/dataset_context_manifest.csv",
        "manifest/dataset_manifest.csv",
        "context_manifest.csv",
    ]
    merged = {}
    for relative_path in paths:
        for row in read_csv(root / relative_path):
            name = dataset_name(row)
            if name:
                merged.setdefault(name, {}).update(
                    {key: value for key, value in row.items() if value not in (None, "")}
                )
    return merged


def load_metric_rows(root):
    path = first_existing(root, [
        "metrics/prediction_metrics.csv",
        "metrics/model_metrics.csv",
        "demo_index/demo_model_metrics.csv",
    ])
    rows = read_csv(path) if path else []
    if rows:
        return rows, str(path)

    rows = []
    predictions_root = root / "predictions"
    for metrics_path in predictions_root.glob("*/*/*/metrics.json"):
        model_dir = metrics_path.parent
        try:
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        row = clean_row(metrics)
        row.update({
            "dataset": model_dir.parent.parent.name,
            "target_gene": model_dir.parent.name,
            "model": model_dir.name,
            "model_key": model_dir.name,
            "model_display_name": MODEL_LABELS.get(model_dir.name, model_dir.name),
            "status": "success" if (model_dir / "_SUCCESS").exists() else "unknown",
            "metrics_path": str(metrics_path),
            "top_changed_genes_path": str(model_dir / "top_changed_genes.csv"),
            "whole_dataset_pseudobulk_path": str(model_dir / "whole_dataset_pseudobulk.csv.gz"),
            "celltype_pseudobulk_path": str(model_dir / "celltype_pseudobulk.csv.gz"),
            "summary_arrays_path": str(model_dir / "summary_arrays.npz"),
        })
        rows.append(row)
    return rows, str(predictions_root)


def top_gene_rows(root, row, dataset, gene, model):
    raw_path = row.get("top_changed_genes_path") or row.get("top_genes_path")
    path = Path(str(raw_path)) if raw_path else (
        root / "predictions" / dataset / gene / model / "top_changed_genes.csv"
    )
    if not path.is_absolute():
        path = root / path
    return read_csv(path), str(path)


def path_value(root, row, keys, fallback):
    value = next((row.get(key) for key in keys if row.get(key)), None)
    path = Path(str(value)) if value else fallback
    if not path.is_absolute():
        path = root / path
    return str(path)


class Command(BaseCommand):
    help = "Import all completed Virtual KO outputs into the VKDB database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--root",
            default=getattr(
                settings,
                "VIRTUAL_KO_ROOT",
                str(Path(settings.BASE_DIR) / "data" / "virtual_ko"),
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate and report the import, then roll back database changes.",
        )

    def handle(self, *args, **options):
        root = Path(options["root"]).expanduser().resolve()
        if not root.is_dir():
            raise CommandError(f"Virtual KO root does not exist: {root}")

        rows, source = load_metric_rows(root)
        if not rows:
            raise CommandError(
                "No prediction metrics were found in metrics/ or predictions/."
            )

        metadata = metadata_rows(root)
        consensus_path = first_existing(root, [
            "metrics/consensus_metrics.csv",
            "demo_index/demo_consensus.csv",
        ])
        agreement_path = first_existing(root, [
            "metrics/model_agreement.csv",
            "demo_index/demo_model_agreement.csv",
        ])

        consensus = {}
        for row in read_csv(consensus_path) if consensus_path else []:
            key = (dataset_name(row), target_gene(row).upper())
            if all(key):
                consensus[key] = row

        agreement_maps = defaultdict(dict)
        for row in read_csv(agreement_path) if agreement_path else []:
            key = (dataset_name(row), target_gene(row).upper())
            if all(key):
                pair = tuple(sorted((
                    str(row.get("model_A") or ""),
                    str(row.get("model_B") or ""),
                )))
                agreement_maps[key][pair] = row

        deduplicated = {}
        skipped_incomplete = 0
        for row in rows:
            dataset = dataset_name(row)
            gene = target_gene(row).upper()
            model = model_name(row)
            status = str(row.get("status") or "success").lower()
            if not dataset or not gene or not model or status not in {"success", "ok", "complete", "completed"}:
                skipped_incomplete += 1
                continue
            deduplicated[(dataset, gene, model)] = row

        task_fields = existing_fields(VirtualKOTask)
        prediction_fields = existing_fields(ModelPrediction)
        relation_fields = [
            field
            for field in ModelPrediction._meta.fields
            if getattr(field, "related_model", None) is VirtualKOTask
        ]
        if not relation_fields:
            raise CommandError("ModelPrediction has no foreign key to VirtualKOTask.")
        task_fk = relation_fields[0].name

        model_identity_field = next(
            (name for name in ("model_name", "model_key", "model") if name in prediction_fields),
            None,
        )
        if not model_identity_field:
            raise CommandError("Could not identify the ModelPrediction model-name field.")

        created_tasks = updated_tasks = created_predictions = updated_predictions = 0
        imported_top_rows = 0

        with transaction.atomic():
            task_cache = {}
            for (dataset, gene, model), row in sorted(deduplicated.items()):
                task_key = (dataset, gene)
                task = task_cache.get(task_key)
                if task is None:
                    meta = metadata.get(dataset, {})
                    task_defaults = {
                        "prediction_enabled": True,
                        "validation_enabled": False,
                        "qc_status": meta.get("qc_status") or "ready",
                        "prediction_root": str(root / "predictions" / dataset),
                        "consensus_metrics": consensus.get(task_key, {}),
                        "agreement_metrics": list(
                            agreement_maps.get(task_key, {}).values()
                        ),
                    }
                    for field in (
                        "context_type",
                        "context_name",
                        "disease_name",
                        "biological_process",
                        "cell_type",
                        "study_design",
                        "background_condition",
                        "source_file",
                        "notes",
                    ):
                        if meta.get(field) not in (None, ""):
                            task_defaults[field] = meta[field]
                    if "context_name" in task_fields and not task_defaults.get("context_name"):
                        task_defaults["context_name"] = (
                            meta.get("disease_name")
                            or meta.get("biological_process")
                            or dataset
                        )
                    task, task_created = VirtualKOTask.objects.update_or_create(
                        dataset_name=dataset,
                        target_gene=gene,
                        defaults=keep_fields(task_defaults, task_fields),
                    )
                    task_cache[task_key] = task
                    created_tasks += int(task_created)
                    updated_tasks += int(not task_created)

                model_dir = root / "predictions" / dataset / gene / model
                top_rows, top_path = top_gene_rows(root, row, dataset, gene, model)
                if not top_rows:
                    skipped_incomplete += 1
                    continue
                imported_top_rows += len(top_rows)

                identity_keys = {
                    "dataset", "dataset_name", "target_gene", "gene", "model",
                    "model_name", "model_key", "model_display_name", "status",
                    "metrics_path", "top_changed_genes_path", "top_genes_path",
                    "whole_dataset_pseudobulk_path", "whole_dataset_path",
                    "celltype_pseudobulk_path", "celltype_path", "summary_arrays_path",
                }
                metric_values = {
                    key: value for key, value in row.items() if key not in identity_keys
                }
                prediction_defaults = {
                    "model_display_name": model_label(model, row),
                    "status": row.get("status") or "success",
                    "metrics": metric_values,
                    "top_changed_genes": top_rows,
                    "metrics_path": path_value(
                        root, row, ("metrics_path",), model_dir / "metrics.json"
                    ),
                    "top_genes_path": top_path,
                    "whole_dataset_path": path_value(
                        root,
                        row,
                        ("whole_dataset_path", "whole_dataset_pseudobulk_path"),
                        model_dir / "whole_dataset_pseudobulk.csv.gz",
                    ),
                    "celltype_path": path_value(
                        root,
                        row,
                        ("celltype_path", "celltype_pseudobulk_path"),
                        model_dir / "celltype_pseudobulk.csv.gz",
                    ),
                    "summary_arrays_path": path_value(
                        root,
                        row,
                        ("summary_arrays_path",),
                        model_dir / "summary_arrays.npz",
                    ),
                }
                lookup = {task_fk: task, model_identity_field: model}
                prediction, prediction_created = ModelPrediction.objects.update_or_create(
                    **lookup,
                    defaults=keep_fields(prediction_defaults, prediction_fields),
                )
                created_predictions += int(prediction_created)
                updated_predictions += int(not prediction_created)

            if options["dry_run"]:
                transaction.set_rollback(True)

        mode = "DRY RUN (rolled back)" if options["dry_run"] else "IMPORT COMPLETE"
        self.stdout.write(self.style.SUCCESS(mode))
        self.stdout.write(f"Prediction source: {source}")
        self.stdout.write(f"Unique successful model outputs: {len(deduplicated):,}")
        self.stdout.write(
            f"Tasks: {created_tasks:,} created, {updated_tasks:,} updated"
        )
        self.stdout.write(
            f"Model predictions: {created_predictions:,} created, "
            f"{updated_predictions:,} updated"
        )
        self.stdout.write(f"Top-gene rows loaded: {imported_top_rows:,}")
        self.stdout.write(f"Incomplete or invalid rows skipped: {skipped_incomplete:,}")
