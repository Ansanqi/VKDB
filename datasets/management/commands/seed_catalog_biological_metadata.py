from django.core.management.base import BaseCommand
from django.db.models import Q

from datasets.models import (
    CellType,
    Dataset,
    DatasetBiologicalAnnotation,
    DiseaseType,
)


ANNOTATIONS = {
    "GSE176038": {
        "context_type": "biological_process",
        "context_name": "Aging and cell fate",
        "study_design": "CRISPR screen",
        "cell_types": ["iPSC"],
        "diseases": [],
    },
    "GSE208240": {
        "context_type": "infectious_disease",
        "context_name": "SARS-CoV-2 infection",
        "study_design": "CRISPRi Perturb-seq",
        "cell_types": ["Calu-3"],
        "diseases": [("COVID-19", "Infectious disease")],
    },
    "GSE247599": {
        "context_type": "infectious_disease",
        "context_name": "HIV latency reversal",
        "study_design": "CRISPR Perturb-seq",
        "cell_types": ["Jurkat"],
        "diseases": [("HIV/AIDS", "Infectious disease")],
    },
    "GSE249595": {
        "context_type": "cancer_cell_line",
        "context_name": "T-cell signaling",
        "study_design": "Genome-scale CRISPRi Perturb-seq",
        "cell_types": ["Jurkat"],
        "diseases": [("T-cell leukemia", "Cell-line origin - Hematologic malignancy")],
    },
}

for condition, label in {
    "IFNB": "Interferon beta stimulation",
    "IFNG": "Interferon gamma stimulation",
    "INS": "Insulin stimulation",
    "TGFB": "Transforming growth factor beta stimulation",
    "TNFA": "Tumor necrosis factor alpha stimulation",
}.items():
    ANNOTATIONS[f"GSE281048_{condition}"] = {
        "context_type": "stimulus_response",
        "context_name": label,
        "study_design": "CRISPRi Perturb-seq",
        "cell_types": ["A549", "MCF7", "HT29", "HAP1", "BxPC3", "K562"],
        "diseases": [
            ("Lung cancer", "Cell-line origin - Solid tumor"),
            ("Breast cancer", "Cell-line origin - Solid tumor"),
            ("Colorectal cancer", "Cell-line origin - Solid tumor"),
            ("Pancreatic cancer", "Cell-line origin - Solid tumor"),
            ("Chronic myeloid leukemia", "Cell-line origin - Hematologic malignancy"),
        ],
    }


CELL_LINE_RULES = [
    ("A549", "Lung cancer", "Cell-line origin - Solid tumor"),
    ("MCF7", "Breast cancer", "Cell-line origin - Solid tumor"),
    ("HT29", "Colorectal cancer", "Cell-line origin - Solid tumor"),
    ("BXPC3", "Pancreatic cancer", "Cell-line origin - Solid tumor"),
    ("PC9", "Lung cancer", "Cell-line origin - Solid tumor"),
    ("M14", "Melanoma", "Cell-line origin - Solid tumor"),
    ("MELANOMA", "Melanoma", "Cell-line origin - Solid tumor"),
    ("HEPG2", "Hepatocellular carcinoma", "Cell-line origin - Solid tumor"),
    ("K562", "Chronic myeloid leukemia", "Cell-line origin - Hematologic malignancy"),
    ("HAP1", "Chronic myeloid leukemia", "Cell-line origin - Hematologic malignancy"),
    ("JURKAT", "T-cell leukemia", "Cell-line origin - Hematologic malignancy"),
    ("THP-1", "Acute monocytic leukemia", "Cell-line origin - Hematologic malignancy"),
    ("THP1", "Acute monocytic leukemia", "Cell-line origin - Hematologic malignancy"),
]


class Command(BaseCommand):
    help = "Seed normalized disease and cell-line metadata"

    def handle(self, *args, **options):
        updated = 0
        missing = []

        for accession, values in ANNOTATIONS.items():
            dataset = Dataset.objects.filter(
                Q(name=accession)
                | Q(name=accession + ".h5ad")
                | Q(name=accession + ".h5")
            ).first()
            if not dataset:
                missing.append(accession)
                continue

            annotation, _ = DatasetBiologicalAnnotation.objects.update_or_create(
                dataset=dataset,
                defaults={
                    "context_type": values["context_type"],
                    "context_name": values["context_name"],
                    "study_design": values["study_design"],
                },
            )

            cell_types = [
                CellType.objects.get_or_create(name=name)[0]
                for name in values["cell_types"]
            ]
            diseases = [
                DiseaseType.objects.update_or_create(
                    name=name,
                    defaults={"disease_group": group},
                )[0]
                for name, group in values["diseases"]
            ]
            annotation.cell_types.set(cell_types)
            annotation.diseases.set(diseases)
            updated += 1

        enriched = 0
        for dataset in Dataset.objects.select_related("cell_type"):
            searchable = " ".join([
                dataset.name or "",
                dataset.description or "",
                dataset.cell_type.name if dataset.cell_type else "",
            ]).upper()
            matches = [rule for rule in CELL_LINE_RULES if rule[0] in searchable]
            if not matches:
                continue

            annotation, _ = DatasetBiologicalAnnotation.objects.get_or_create(
                dataset=dataset,
                defaults={
                    "context_type": "cancer_cell_line",
                    "context_name": "Cancer cell-line model",
                    "study_design": "Single-cell transcriptomics",
                },
            )
            for token, disease_name, disease_group in matches:
                display_cell = {
                    "BXPC3": "BxPC3",
                    "HEPG2": "HepG2",
                    "MELANOMA": "Melanoma",
                }.get(token, token)
                cell_type = CellType.objects.get_or_create(name=display_cell)[0]
                disease = DiseaseType.objects.update_or_create(
                    name=disease_name,
                    defaults={"disease_group": disease_group},
                )[0]
                annotation.cell_types.add(cell_type)
                annotation.diseases.add(disease)
            enriched += 1

        self.stdout.write(self.style.SUCCESS(f"Annotated datasets: {updated}"))
        self.stdout.write(self.style.SUCCESS(f"Cell-line datasets enriched: {enriched}"))
        if missing:
            self.stdout.write("Not present in the download catalog: " + ", ".join(missing))
        self.stdout.write(
            "Disease types: "
            + ", ".join(DiseaseType.objects.order_by("name").values_list("name", flat=True))
        )
