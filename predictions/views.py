import math
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import render

from .models import ModelPrediction, VirtualKOTask


DOWNLOAD_FIELDS = {
    "metrics": ("metrics_path", "Metrics JSON"),
    "pseudobulk": ("whole_dataset_path", "Whole-dataset pseudobulk"),
    "celltype": ("celltype_path", "Cell-type pseudobulk"),
    "top-genes": ("top_genes_path", "Top changed genes"),
    "summary": ("summary_arrays_path", "Summary arrays"),
}


def numeric(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def signed_delta(value):
    return f"{value:+.4f}"


def percent_display(value):
    value = numeric(value)
    return "N/A" if value is None else f"{value:.1%}"


def model_key(value):
    value = "".join(character for character in str(value).lower() if character.isalnum())
    if "hypergat" in value or "hgat" in value:
        return "hgat"
    if "hgnn" in value or "hgcn" in value:
        return "hgcn"
    if "gcn" in value:
        return "gcn"
    return value


def prediction_key(prediction):
    for field in ("model_name", "model_key", "model"):
        value = getattr(prediction, field, "")
        if value:
            return model_key(value)
    return model_key(prediction.model_display_name)


def prediction_delta_map(prediction, target_gene=""):
    result = {}
    for row in prediction.top_changed_genes or []:
        gene = str(row.get("response_gene") or "").strip()
        delta = numeric(row.get("delta"))
        if gene and delta is not None and gene != target_gene and gene not in result:
            result[gene] = delta
    return result


def direct_direction_agreement(prediction_a, prediction_b):
    deltas_a = prediction_delta_map(prediction_a)
    deltas_b = prediction_delta_map(prediction_b)
    shared = set(deltas_a).intersection(deltas_b)
    shared = [gene for gene in shared if deltas_a[gene] and deltas_b[gene]]
    if not shared:
        return None
    return sum((deltas_a[gene] > 0) == (deltas_b[gene] > 0) for gene in shared) / len(shared)


def select_primary_model(predictions, agreement_metrics):
    if not predictions:
        return None, None, []

    by_key = {prediction_key(prediction): prediction for prediction in predictions}
    pair_metrics = {}
    for row in agreement_metrics or []:
        first = model_key(row.get("model_A", ""))
        second = model_key(row.get("model_B", ""))
        if first in by_key and second in by_key and first != second:
            pair_metrics[frozenset((first, second))] = {
                "direction": numeric(row.get("direction_agreement_top100")),
                "pearson": numeric(row.get("delta_pearson")),
            }

    scores = []
    for key, prediction in by_key.items():
        direction_values = []
        pearson_values = []
        for other_key, other_prediction in by_key.items():
            if other_key == key:
                continue
            metrics = pair_metrics.get(frozenset((key, other_key)), {})
            direction = metrics.get("direction")
            if direction is None:
                direction = direct_direction_agreement(prediction, other_prediction)
            if direction is not None:
                direction_values.append(direction)
            pearson = metrics.get("pearson")
            if pearson is not None:
                pearson_values.append(pearson)
        direction_score = (
            sum(direction_values) / len(direction_values) if direction_values else None
        )
        pearson_score = sum(pearson_values) / len(pearson_values) if pearson_values else None
        scores.append({
            "prediction": prediction,
            "direction_score": direction_score,
            "pearson_score": pearson_score,
        })

    scores.sort(key=lambda row: (
        -(row["direction_score"] if row["direction_score"] is not None else -1),
        -(row["pearson_score"] if row["pearson_score"] is not None else -2),
        row["prediction"].model_display_name.lower(),
    ))
    primary = scores[0]
    constraints = [
        prediction.model_display_name
        for prediction in predictions
        if prediction is not primary["prediction"]
    ]
    return primary["prediction"], primary["direction_score"], constraints


def build_corrected_genes(predictions, primary_prediction, target_gene):
    if not primary_prediction:
        return [], [], []

    model_deltas = {
        prediction.model_display_name: prediction_delta_map(prediction, target_gene)
        for prediction in predictions
    }
    primary_name = primary_prediction.model_display_name
    primary_rows = sorted(
        primary_prediction.top_changed_genes or [],
        key=lambda row: numeric(row.get("rank")) or 999999,
    )
    rows = []
    seen = set()
    for primary_rank, source_row in enumerate(primary_rows, start=1):
        gene = str(source_row.get("response_gene") or "").strip()
        primary_delta = numeric(source_row.get("delta"))
        if not gene or primary_delta is None or gene == target_gene or gene in seen:
            continue
        seen.add(gene)
        available = {
            model_name: deltas[gene]
            for model_name, deltas in model_deltas.items()
            if gene in deltas and deltas[gene] != 0
        }
        minimum_models = 2 if len(predictions) > 1 else 1
        if len(available) < minimum_models:
            continue

        positive = sum(delta > 0 for delta in available.values())
        negative = sum(delta < 0 for delta in available.values())
        if positive == negative:
            continue
        direction = "UP" if positive > negative else "DOWN"
        support = positive if direction == "UP" else negative
        constraint_support = sum(
            (delta > 0) == (direction == "UP")
            for model_name, delta in available.items()
            if model_name != primary_name
        )
        if len(predictions) > 1 and constraint_support < 1:
            continue

        supporting_deltas = [
            delta for delta in available.values()
            if (delta > 0) == (direction == "UP")
        ]
        corrected_delta = sum(supporting_deltas) / len(supporting_deltas)
        primary_direction = "UP" if primary_delta > 0 else "DOWN"
        rows.append({
            "gene": gene,
            "direction": direction,
            "corrected_delta": corrected_delta,
            "corrected_delta_display": signed_delta(corrected_delta),
            "support": support,
            "models_reported": len(available),
            "status": "Corrected" if primary_direction != direction else "Confirmed",
            "primary_rank": numeric(source_row.get("rank")) or primary_rank,
        })

    rows.sort(key=lambda row: (row["primary_rank"], -abs(row["corrected_delta"])))
    for index, row in enumerate(rows[:20], start=1):
        row["rank"] = index
    top_rows = rows[:20]
    up_genes = [row for row in rows if row["direction"] == "UP"][:8]
    down_genes = [row for row in rows if row["direction"] == "DOWN"][:8]
    return top_rows, up_genes, down_genes





def prediction_explorer(request):
    tasks = VirtualKOTask.objects.filter(
        prediction_enabled=True,
    ).prefetch_related("model_predictions")

    # Build human-readable contexts. context_type is an internal category such
    # as "biological_process"; users should see the actual disease/process name.
    def readable_context(row):
        dataset = str(row.get("dataset_name") or "").strip()
        return next(
            (
                str(value).strip()
                for value in (
                    row.get("context_name"),
                    row.get("disease_name"),
                    row.get("biological_process"),
                )
                if value and str(value).strip() and str(value).strip() != dataset
            ),
            "",
        )

    context_labels = set()
    datasets_by_context = {}
    all_dataset_names = set()
    for row in tasks.values(
        "dataset_name",
        "context_name",
        "disease_name",
        "biological_process",
    ):
        dataset = str(row.get("dataset_name") or "").strip()
        if dataset:
            all_dataset_names.add(dataset)
        label = readable_context(row)
        if label:
            context_labels.add(label)
            datasets_by_context.setdefault(label, set()).add(dataset)
    context_options = sorted(context_labels, key=str.casefold)
    dataset_options_by_context = {
        "": sorted(all_dataset_names, key=str.casefold),
        **{
            label: sorted(names, key=str.casefold)
            for label, names in datasets_by_context.items()
        },
    }

    selected_context = (
        request.GET.get("context_name")
        or request.GET.get("context_type")
        or ""
    ).strip()
    selected_dataset = request.GET.get("dataset_name", "").strip()
    selected_gene = request.GET.get("target_gene", "").strip().upper()

    context_tasks = tasks
    if selected_context:
        from django.db.models import Q

        context_tasks = context_tasks.filter(
            Q(context_name__iexact=selected_context)
            | Q(disease_name__iexact=selected_context)
            | Q(biological_process__iexact=selected_context)
        )

    dataset_names = list(
        context_tasks.values_list("dataset_name", flat=True)
        .distinct()
        .order_by("dataset_name")
    )
    if selected_dataset not in dataset_names:
        selected_dataset = dataset_names[0] if dataset_names else ""

    # All choices are sent to the page so changing Dataset immediately rebuilds
    # the datalist without requiring an intermediate form submission.
    gene_options_by_dataset = {}
    pairs = tasks.values_list("dataset_name", "target_gene").distinct()
    for dataset, gene in pairs:
        dataset = str(dataset or "").strip()
        gene = str(gene or "").strip().upper()
        if dataset and gene:
            gene_options_by_dataset.setdefault(dataset, []).append(gene)
    for dataset, genes_for_dataset in gene_options_by_dataset.items():
        gene_options_by_dataset[dataset] = sorted(set(genes_for_dataset), key=str.casefold)

    genes = gene_options_by_dataset.get(selected_dataset, [])
    if not selected_gene and genes:
        selected_gene = genes[0]

    filtered = context_tasks
    if selected_dataset:
        filtered = filtered.filter(dataset_name=selected_dataset)
    if selected_gene:
        filtered = filtered.filter(target_gene__iexact=selected_gene)
    task = filtered.order_by("dataset_name", "target_gene").first()

    context_display = "Not specified"
    if task:
        context_display = next(
            (
                str(value).strip()
                for value in (
                    task.context_name,
                    task.disease_name,
                    task.biological_process,
                )
                if value
                and str(value).strip()
                and str(value).strip() != task.dataset_name
            ),
            "Not specified",
        )

    consensus_rows, up_genes, down_genes = [], [], []
    primary_model_name = "N/A"
    primary_consistency_score = None
    constraint_model_names = []
    model_count = 0
    if task:
        predictions = list(task.model_predictions.all())
        model_count = len(predictions)
        primary_prediction, primary_consistency_score, constraint_model_names = (
            select_primary_model(predictions, task.agreement_metrics)
        )
        if primary_prediction:
            primary_model_name = primary_prediction.model_display_name
        consensus_rows, up_genes, down_genes = build_corrected_genes(
            predictions,
            primary_prediction,
            task.target_gene,
        )

    return render(request, "predictions/explorer.html", {
        "task": task,
        "context_options": context_options,
        "context_display": context_display,
        "dataset_names": dataset_names,
        "genes": genes,
        "gene_options_by_dataset": gene_options_by_dataset,
        "dataset_options_by_context": dataset_options_by_context,
        "selected_context": selected_context,
        "selected_dataset": selected_dataset,
        "selected_gene": selected_gene,
        "selected_dataset_gene_count": len(genes),
        "primary_model_name": primary_model_name,
        "primary_consistency_score": percent_display(primary_consistency_score),
        "constraint_models_display": ", ".join(constraint_model_names) or "None",
        "model_count": model_count,
        "consensus_rows": consensus_rows,
        "up_genes": up_genes,
        "down_genes": down_genes,
    })

def download_prediction_file(request, prediction_id, file_kind):
    try:
        field, _label = DOWNLOAD_FIELDS[file_kind]
    except KeyError as exc:
        raise Http404("Unknown result type") from exc

    try:
        prediction = ModelPrediction.objects.get(pk=prediction_id)
    except ModelPrediction.DoesNotExist as exc:
        raise Http404("Prediction not found") from exc

    raw_path = getattr(prediction, field, "")
    if not raw_path:
        raise Http404("Result file is unavailable")

    root = Path(settings.VIRTUAL_KO_ROOT).resolve()
    path = Path(raw_path).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise Http404("Invalid result path") from exc

    if not path.is_file():
        raise Http404("Result file does not exist")

    return FileResponse(path.open("rb"), as_attachment=True, filename=path.name)
