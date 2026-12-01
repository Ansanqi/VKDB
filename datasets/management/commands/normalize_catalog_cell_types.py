import re

from django.core.management.base import BaseCommand

from datasets.models import (
    CellType,
    Dataset,
    DatasetBiologicalAnnotation,
)


ALIASES = {
    "a549": "A549",
    "bxpc3": "BxPC3",
    "calu-3": "Calu-3",
    "calu3": "Calu-3",
    "endothelial": "Endothelial",
    "hap1": "HAP1",
    "hepg2": "HepG2",
    "hspcs": "HSPCs",
    "ht29": "HT29",
    "ipsc": "iPSC",
    "jurkat": "Jurkat",
    "jurkat hiv": "Jurkat",
    "k562": "K562",
    "kidney": "Kidney",
    "liver": "Liver",
    "m14": "M14",
    "mcf7": "MCF7",
    "mcsc": "McSC",
    "melanoma": "Melanoma",
    "myeloid": "Myeloid",
    "lymphoid": "Lymphoid",
    "pc9": "PC9",
    "rpe1": "RPE1",
    "thp-1": "THP-1",
    "thp1": "THP-1",
}

INVALID_VALUES = {"", "unknown", "nan", "none", "not annotated"}
SPLIT_PATTERN = re.compile(r"\s*[,;/|]+\s*")


def normalized_names(raw_name):
    names = []
    for part in SPLIT_PATTERN.split((raw_name or "").strip()):
        value = re.sub(r"\s+", " ", part).strip()
        lowered = value.casefold()
        if (
            lowered in INVALID_VALUES
            or re.fullmatch(r"gse\d+", lowered)
            or "vehicle" in lowered
            or "mitoq" in lowered
        ):
            continue
        canonical = ALIASES.get(lowered, value)
        if canonical and canonical.casefold() not in {item.casefold() for item in names}:
            names.append(canonical)
    return names


def canonical_object(name):
    exact = CellType.objects.filter(name=name).first()
    if exact:
        return exact
    case_match = CellType.objects.filter(name__iexact=name).order_by("id").first()
    if case_match:
        case_match.name = name
        case_match.save(update_fields=["name"])
        return case_match
    return CellType.objects.create(name=name)


class Command(BaseCommand):
    help = "Split compound cell types and merge case-insensitive aliases"

    def handle(self, *args, **options):
        updated_datasets = 0
        used_ids = set()

        queryset = Dataset.objects.select_related("cell_type").prefetch_related(
            "biological_annotation__cell_types"
        )
        for dataset in queryset:
            try:
                annotation = dataset.biological_annotation
                source_names = list(
                    annotation.cell_types.values_list("name", flat=True)
                )
            except DatasetBiologicalAnnotation.DoesNotExist:
                annotation = DatasetBiologicalAnnotation.objects.create(dataset=dataset)
                source_names = []

            if dataset.cell_type_id:
                source_names.append(dataset.cell_type.name)

            canonical_names = []
            seen = set()
            for source_name in source_names:
                for name in normalized_names(source_name):
                    key = name.casefold()
                    if key not in seen:
                        seen.add(key)
                        canonical_names.append(name)

            if not canonical_names:
                annotation.cell_types.clear()
                continue

            canonical_types = [
                canonical_object(name) for name in sorted(canonical_names, key=str.casefold)
            ]
            annotation.cell_types.set(canonical_types)
            used_ids.update(item.id for item in canonical_types)

            primary = canonical_types[0]
            if dataset.cell_type_id != primary.id:
                dataset.cell_type = primary
                dataset.save(update_fields=["cell_type"])
            updated_datasets += 1

        visible = list(
            CellType.objects.filter(id__in=used_ids)
            .order_by("name")
            .values_list("name", flat=True)
        )
        self.stdout.write(self.style.SUCCESS(
            f"Normalized cell types for {updated_datasets} datasets."
        ))
        self.stdout.write(f"Visible cell types ({len(visible)}):")
        for name in visible:
            self.stdout.write(f"  - {name}")
