import csv
from pathlib import Path

from django.core.management.base import BaseCommand
from datasets.models import CellType, Dataset


class Command(BaseCommand):
    help = "Import dataset inventory from CSV."

    def add_arguments(self, parser):
        parser.add_argument("--csv", required=True)

    def handle(self, *args, **options):
        csv_path = Path(options["csv"])

        if not csv_path.exists():
            raise FileNotFoundError(csv_path)

        count = 0

        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)

            for row in reader:
                cell_type, _ = CellType.objects.get_or_create(
                    name=row["cell_type"].strip()
                )

                Dataset.objects.update_or_create(
                    name=row["name"].strip(),
                    defaults={
                        "cell_type": cell_type,
                        "target_gene_summary": row.get("target_gene", "").strip(),
                        "data_category": row.get("data_category", "").strip(),
                        "data_dimension": row.get("data_dimension", "").strip(),
                        "description": row.get("description", "").strip(),
                        "file_path": row.get("file_path", "").strip(),
                        "file_size": row.get("file_size", "").strip(),
                        "obs_preview_path": row.get("obs_preview_path", "").strip(),
                    },
                )

                count += 1

        self.stdout.write(self.style.SUCCESS(f"Imported {count} datasets."))
