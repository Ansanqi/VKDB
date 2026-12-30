from pathlib import Path

from django.core.management.base import BaseCommand

from datasets.models import DatasetBiologicalAnnotation
from predictions.models import VirtualKOTask


CURATED_CONTEXTS = {
    "GSE176038": ("biological_process", "Aging and cell fate", "", "iPSC"),
    "GSE196341": ("disease", "Chronic obstructive pulmonary disease (COPD)", "COPD", ""),
    "GSE208240": ("infectious_disease", "SARS-CoV-2 infection", "COVID-19", "Calu-3"),
    "GSE214237": ("infectious_disease", "Tuberculosis treatment response", "Tuberculosis", ""),
    "GSE221117": ("biological_process", "Aging and drug response", "", ""),
    "GSE247484": ("infectious_disease", "Aging, sex, and HIV infection", "HIV/AIDS", ""),
    "GSE247599": ("infectious_disease", "HIV latency reversal", "HIV/AIDS", "Jurkat"),
    "GSE249595": ("cancer_cell_line", "T-cell signaling", "T-cell leukemia", "Jurkat"),
    "GSE262298": ("infectious_disease", "COVID-19 drug response", "COVID-19", ""),
    "GSE293118": ("neurodegenerative_disease", "Alzheimer's disease", "Alzheimer's disease", ""),
    "GSE281048_IFNB": ("stimulus_response", "Interferon beta stimulation", "Cancer cell-line models", "A549, MCF7, HT29, HAP1, BxPC3, K562"),
    "GSE281048_IFNG": ("stimulus_response", "Interferon gamma stimulation", "Cancer cell-line models", "A549, MCF7, HT29, HAP1, BxPC3, K562"),
    "GSE281048_INS": ("stimulus_response", "Insulin stimulation", "Cancer cell-line models", "A549, MCF7, HT29, HAP1, BxPC3, K562"),
    "GSE281048_TGFB": ("stimulus_response", "Transforming growth factor beta stimulation", "Cancer cell-line models", "A549, MCF7, HT29, HAP1, BxPC3, K562"),
    "GSE281048_TNFA": ("stimulus_response", "Tumor necrosis factor alpha stimulation", "Cancer cell-line models", "A549, MCF7, HT29, HAP1, BxPC3, K562"),
}


def normalize_dataset_name(value):
    name = Path(str(value or "")).name
    lowered = name.lower()
    for suffix in (".h5ad", ".h5"):
        if lowered.endswith(suffix):
            return name[:-len(suffix)]
    return name


class Command(BaseCommand):
    help = "Synchronize Data Catalog biological annotations into Virtual KO tasks"

    def handle(self, *args, **options):
        task_fields = {field.name for field in VirtualKOTask._meta.get_fields()}
        catalog = {}
        annotations = DatasetBiologicalAnnotation.objects.select_related(
            "dataset", "dataset__cell_type"
        ).prefetch_related("diseases", "cell_types")

        for annotation in annotations:
            diseases = ", ".join(
                annotation.diseases.order_by("name").values_list("name", flat=True)
            )
            cells = ", ".join(
                annotation.cell_types.order_by("name").values_list("name", flat=True)
            )
            if not cells and annotation.dataset.cell_type_id:
                cells = annotation.dataset.cell_type.name
            catalog[normalize_dataset_name(annotation.dataset.name)] = {
                "context_type": annotation.context_type or "",
                "context_name": annotation.context_name or diseases,
                "disease_name": diseases,
                "cell_type": cells,
                "study_design": annotation.study_design or "",
            }

        for accession, (context_type, context_name, disease_name, cell_type) in CURATED_CONTEXTS.items():
            if not catalog.get(accession, {}).get("context_name"):
                catalog[accession] = {
                    "context_type": context_type,
                    "context_name": context_name,
                    "disease_name": disease_name,
                    "cell_type": cell_type,
                    "study_design": "",
                }

        updated_tasks = 0
        updated_datasets = 0
        unresolved = []
        dataset_names = VirtualKOTask.objects.filter(
            prediction_enabled=True
        ).values_list("dataset_name", flat=True).distinct().order_by("dataset_name")

        for dataset_name in dataset_names:
            metadata = catalog.get(normalize_dataset_name(dataset_name))
            if not metadata or not metadata.get("context_name"):
                unresolved.append(dataset_name)
                continue
            values = {
                key: value for key, value in metadata.items()
                if key in task_fields and value
            }
            if "biological_process" in task_fields and metadata.get("context_name"):
                values["biological_process"] = metadata["context_name"]
            count = VirtualKOTask.objects.filter(
                prediction_enabled=True,
                dataset_name=dataset_name,
            ).update(**values)
            updated_tasks += count
            updated_datasets += 1

        contexts = VirtualKOTask.objects.filter(
            prediction_enabled=True
        ).exclude(context_name="").values_list(
            "context_name", flat=True
        ).distinct().count()
        self.stdout.write(self.style.SUCCESS(
            f"Updated {updated_tasks} tasks across {updated_datasets} datasets."
        ))
        self.stdout.write(self.style.SUCCESS(
            f"Readable Biological Context options now available: {contexts}"
        ))
        if unresolved:
            self.stdout.write(self.style.WARNING(
                "No catalog annotation found for: " + ", ".join(unresolved)
            ))
            self.stdout.write(
                "Add DatasetBiologicalAnnotation records for these datasets, then run this command again."
            )
