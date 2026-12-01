from pathlib import Path

import pandas as pd
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from predictions.models import ModelPrediction, VirtualKOTask


MODEL_NAMES = {
    "GCN_diff": "GCN-diff",
    "HGNN_diff": "HGCN-diff",
    "HyperGAT_diff": "HGAT-diff",
}


def clean(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        value = value.item()
    return value


def clean_text(value):
    value = clean(value)
    return "" if value is None else str(value)


def clean_record(record):
    return {
        str(key): clean(value)
        for key, value in record.items()
    }


def as_bool(value):
    value = clean(value)
    return str(value).strip().lower() in {
        "1", "true", "yes", "y"
    }


class Command(BaseCommand):
    help = "Import the GSE176038 virtual KO demo"

    def handle(self, *args, **options):
        root = Path(settings.VIRTUAL_KO_ROOT)
        demo_dir = root / "demo_index"

        context_path = (
            root / "manifest" /
            "biological_context_demo.csv"
        )
        metrics_path = (
            demo_dir / "demo_model_metrics.csv"
        )
        top_path = (
            demo_dir / "demo_top_changed_genes.csv"
        )
        consensus_path = (
            demo_dir / "demo_consensus.csv"
        )
        agreement_path = (
            demo_dir / "demo_model_agreement.csv"
        )

        required = [
            context_path,
            metrics_path,
            top_path,
            consensus_path,
            agreement_path,
        ]

        missing = [str(p) for p in required if not p.exists()]
        if missing:
            raise CommandError(
                "Missing Demo files:\n" + "\n".join(missing)
            )

        context_df = pd.read_csv(context_path)
        metrics_df = pd.read_csv(metrics_path)
        top_df = pd.read_csv(top_path)
        consensus_df = pd.read_csv(consensus_path)
        agreement_df = pd.read_csv(agreement_path)

        if context_df.empty or metrics_df.empty:
            raise CommandError("Demo metadata is empty")

        context = clean_record(
            context_df.iloc[0].to_dict()
        )

        dataset_name = clean_text(
            context.get("dataset_name")
        )

        genes = (
            metrics_df["target_gene"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )
        if len(genes) != 1:
            raise CommandError(
                f"Expected one Demo target gene, found: {genes}"
            )

        target_gene = genes[0]

        consensus_match = consensus_df[
            (consensus_df["dataset"].astype(str) == dataset_name)
            & (
                consensus_df["target_gene"].astype(str)
                == target_gene
            )
        ]

        agreement_match = agreement_df[
            (agreement_df["dataset"].astype(str) == dataset_name)
            & (
                agreement_df["target_gene"].astype(str)
                == target_gene
            )
        ]

        consensus = (
            clean_record(consensus_match.iloc[0].to_dict())
            if not consensus_match.empty
            else {}
        )

        agreements = [
            clean_record(row)
            for row in agreement_match.to_dict("records")
        ]

        task, created = VirtualKOTask.objects.update_or_create(
            dataset_name=dataset_name,
            target_gene=target_gene,
            defaults={
                "disease_name": clean_text(
                    context.get("disease_name")
                ),
                "context_type": clean_text(
                    context.get("context_type")
                ),
                "context_name": clean_text(
                    context.get("context_name")
                ),
                "biological_process": clean_text(
                    context.get("biological_process")
                ),
                "cell_type": clean_text(
                    context.get("cell_type")
                ),
                "study_design": clean_text(
                    context.get("study_design")
                ),
                "background_condition": clean_text(
                    context.get("background_condition")
                ),
                "prediction_enabled": as_bool(
                    context.get("prediction_enabled")
                ),
                "validation_enabled": as_bool(
                    context.get("validation_enabled")
                ),
                "qc_status": clean_text(
                    context.get("qc_status")
                ),
                "source_file": clean_text(
                    context.get("source_file")
                ),
                "prediction_root": clean_text(
                    context.get("prediction_root")
                ),
                "consensus_metrics": consensus,
                "agreement_metrics": agreements,
            },
        )

        excluded = {
            "dataset",
            "model",
            "target_gene",
            "model_key",
            "model_display_name",
            "status",
            "metrics_path",
            "top_changed_genes_path",
            "whole_dataset_pseudobulk_path",
            "celltype_pseudobulk_path",
            "summary_arrays_path",
        }

        imported_models = 0

        for raw_row in metrics_df.to_dict("records"):
            row = clean_record(raw_row)
            model_key = clean_text(
                row.get("model_key") or row.get("model")
            )
            display_name = (
                clean_text(row.get("model_display_name"))
                or MODEL_NAMES.get(model_key, model_key)
            )

            metric_values = {
                key: value
                for key, value in row.items()
                if key not in excluded
                and not key.startswith("Validation_")
            }

            if "model_display_name" in top_df.columns:
                model_top = top_df[
                    top_df["model_display_name"].astype(str)
                    == display_name
                ]
            else:
                model_top = top_df[
                    top_df["model"].astype(str) == model_key
                ]

            top_genes = [
                clean_record(item)
                for item in model_top.to_dict("records")
            ]

            ModelPrediction.objects.update_or_create(
                task=task,
                model_key=model_key,
                defaults={
                    "model_display_name": display_name,
                    "status": clean_text(
                        row.get("status")
                    ),
                    "metrics": metric_values,
                    "top_changed_genes": top_genes,
                    "metrics_path": clean_text(
                        row.get("metrics_path")
                    ),
                    "whole_dataset_path": clean_text(
                        row.get(
                            "whole_dataset_pseudobulk_path"
                        )
                    ),
                    "celltype_path": clean_text(
                        row.get(
                            "celltype_pseudobulk_path"
                        )
                    ),
                    "top_genes_path": clean_text(
                        row.get("top_changed_genes_path")
                    ),
                    "summary_arrays_path": clean_text(
                        row.get("summary_arrays_path")
                    ),
                },
            )
            imported_models += 1

        action = "created" if created else "updated"
        self.stdout.write(self.style.SUCCESS(
            f"Demo task {action}: "
            f"{dataset_name} / {target_gene}"
        ))
        self.stdout.write(self.style.SUCCESS(
            f"Imported models: {imported_models}"
        ))
        self.stdout.write(
            f"Context: {task.context_name}"
        )
        self.stdout.write(
            f"Validation enabled: {task.validation_enabled}"
        )
