import csv
import re
from pathlib import Path

from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render

from .models import (
    CellType,
    Dataset,
    DatasetTargetGene,
    DiseaseType,
)


TOP_LEVEL_CONTENT_CHOICES = [
    ("integrated_tissue", "Integrated tissue data"),
    ("disease_cancer", "Disease and cancer data"),
]

PERTURBATION_CONTENT_CHOICES = [
    ("gene_perturbation", "Gene perturbation data"),
    ("drug_perturbation", "Drug perturbation data"),
    ("standardized_expression", "Replogle dataset"),
]


def is_invalid_cell_type(name):
    value = (name or "").strip()
    lowered = value.lower()
    return (
        not value
        or re.fullmatch(r"gse\d+", lowered) is not None
        or lowered in {"unknown", "nan", "none", "not annotated"}
        or "vehicle" in lowered
        or "mitoq" in lowered
    )


def annotation_for(dataset):
    try:
        return dataset.biological_annotation
    except Dataset.biological_annotation.RelatedObjectDoesNotExist:
        return None


def public_cell_types(dataset):
    annotation = annotation_for(dataset)
    if annotation:
        names = [
            item.name for item in annotation.cell_types.all()
            if not is_invalid_cell_type(item.name)
        ]
        if names:
            return ", ".join(sorted(names))
    if dataset.cell_type and not is_invalid_cell_type(dataset.cell_type.name):
        return dataset.cell_type.name
    return "Not annotated"


def public_diseases(dataset):
    annotation = annotation_for(dataset)
    if not annotation:
        return ""
    return ", ".join(
        annotation.diseases.order_by("name").values_list("name", flat=True)
    )


def public_content(dataset):
    description = (dataset.description or "").lower()
    category = (dataset.data_category or "").lower()
    annotation = annotation_for(dataset)
    study_design = (annotation.study_design if annotation else "").lower()

    if "drug perturbation" in description or "drug" in study_design:
        return "drug_perturbation", "Drug perturbation data"
    if (
        "gene perturbation" in description
        or "essential genes" in description
        or "crispr" in description
        or "perturb-seq" in description
        or "crispr" in study_design
        or category in {"gene_perturbation", "perturbase", "scperturb", "geo"}
    ):
        return "gene_perturbation", "Gene perturbation data"
    if category == "combined_data" or " tissue" in description:
        return "integrated_tissue", "Integrated tissue data"
    if "standardized" in category or "standardized" in description:
        return "standardized_expression", "Replogle dataset"
    return "gene_perturbation", "Gene perturbation data"


def decorate_dataset(dataset):
    content_key, content_label = public_content(dataset)
    dataset.public_content_key = content_key
    dataset.public_content = content_label
    dataset.public_cell_type = public_cell_types(dataset)
    dataset.public_disease = public_diseases(dataset)
    return dataset


def base_queryset():
    return Dataset.objects.select_related(
        "cell_type", "biological_annotation"
    ).prefetch_related(
        "biological_annotation__cell_types",
        "biological_annotation__diseases",
    )


def get_filter_options():
    legacy_ids = Dataset.objects.values_list("cell_type_id", flat=True)
    annotation_ids = CellType.objects.filter(
        dataset_annotations__dataset__isnull=False
    ).values_list("id", flat=True)
    usable_ids = set(legacy_ids) | set(annotation_ids)
    cell_types = [
        item for item in CellType.objects.filter(id__in=usable_ids).order_by("name")
        if not is_invalid_cell_type(item.name)
    ]
    diseases = DiseaseType.objects.filter(
        dataset_annotations__dataset__isnull=False
    ).distinct().order_by("disease_group", "name")
    return {
        "cell_types": cell_types,
        "top_level_content_options": TOP_LEVEL_CONTENT_CHOICES,
        "perturbation_content_options": PERTURBATION_CONTENT_CHOICES,
        "disease_options": diseases,
        "dimensions": Dataset.objects.exclude(data_dimension="")
        .values_list("data_dimension", flat=True)
        .distinct().order_by("data_dimension"),
    }




def home_page(request):
    dataset_count = Dataset.objects.count()
    target_gene_count = DatasetTargetGene.objects.values("gene_name").distinct().count()
    prediction_task_count = 0
    try:
        from predictions.models import VirtualKOTask
        prediction_task_count = VirtualKOTask.objects.filter(
            prediction_enabled=True,
        ).count()
    except (ImportError, LookupError):
        pass

    return render(request, "datasets/home.html", {
        "dataset_count": dataset_count,
        "target_gene_count": target_gene_count,
        "prediction_task_count": prediction_task_count,
    })

def search_page(request):
    return render(request, "datasets/search.html", get_filter_options())


def dataset_results(request):
    cell_type_id = request.GET.get("cell_type", "").strip()
    target_gene = request.GET.get("target_gene", "").strip()
    data_content = request.GET.get("data_content", "").strip()
    disease_id = request.GET.get("disease_type", "").strip()
    data_dimension = request.GET.get("data_dimension", "").strip()

    queryset = base_queryset().all().order_by("name")

    if cell_type_id:
        queryset = queryset.filter(
            Q(cell_type_id=cell_type_id)
            | Q(biological_annotation__cell_types__id=cell_type_id)
        ).distinct()

    if disease_id:
        queryset = queryset.filter(
            biological_annotation__diseases__id=disease_id
        ).distinct()

    if target_gene:
        matched_ids = DatasetTargetGene.objects.filter(
            gene_name__icontains=target_gene
        ).values_list("dataset_id", flat=True)
        queryset = queryset.filter(
            Q(target_gene_summary__icontains=target_gene) | Q(id__in=matched_ids)
        )

    if data_dimension:
        queryset = queryset.filter(data_dimension=data_dimension)

    datasets = [decorate_dataset(dataset) for dataset in queryset]
    if data_content == "disease_cancer":
        datasets = [dataset for dataset in datasets if dataset.public_disease]
    elif data_content:
        datasets = [
            dataset for dataset in datasets
            if dataset.public_content_key == data_content
        ]

    context = get_filter_options()
    context.update({
        "datasets": datasets,
        "result_count": len(datasets),
        "selected_cell_type": cell_type_id,
        "selected_target_gene": target_gene,
        "selected_content": data_content,
        "selected_disease": disease_id,
        "selected_dimension": data_dimension,
    })
    return render(request, "datasets/results.html", context)


def dataset_detail(request, dataset_id):
    dataset = get_object_or_404(base_queryset(), id=dataset_id)
    decorate_dataset(dataset)
    obs_columns, obs_rows, obs_error = [], [], ""

    if dataset.obs_table_path:
        obs_path = Path(dataset.obs_table_path)
        if obs_path.exists():
            try:
                with obs_path.open("r", encoding="utf-8-sig", newline="") as file:
                    rows = list(csv.reader(file))
                if rows:
                    obs_columns, obs_rows = rows[0], rows[1:101]
            except Exception as exc:
                obs_error = str(exc)
        else:
            obs_error = "obs table preview file not found."
    else:
        obs_error = "obs table preview has not been generated."

    target_genes = dataset.target_genes.order_by("gene_name").values_list(
        "gene_name", flat=True
    )[:200]
    return render(request, "datasets/detail.html", {
        "dataset": dataset,
        "obs_columns": obs_columns,
        "obs_rows": obs_rows,
        "obs_error": obs_error,
        "target_genes": target_genes,
    })


def dataset_download(request, dataset_id):
    dataset = get_object_or_404(Dataset, id=dataset_id)
    file_path = Path(dataset.file_path)
    if not file_path.exists():
        raise Http404("Dataset file not found.")
    return FileResponse(
        file_path.open("rb"), as_attachment=True, filename=file_path.name
    )


def help_page(request):
    return render(request, "datasets/help.html")
