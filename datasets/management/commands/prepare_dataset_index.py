from pathlib import Path
import re

import anndata as ad
from django.core.management.base import BaseCommand

from datasets.models import Dataset, DatasetTargetGene


TARGET_GENE_COLUMNS = [
    "target_gene",
    "gene",
    "gene_name",
    "perturbation",
    "perturbation_name",
    "guide_target",
    "sgRNA_target",
]

SKIP_VALUES = {
    "",
    "nan",
    "none",
    "null",
    "control",
    "ctrl",
    "negative_control",
    "non-targeting",
    "non_targeting",
    "ntc",
    "mock",
}


def clean_gene_value(value):
    value = str(value).strip()
    if not value:
        return []

    parts = re.split(r"[,;/|]+", value)
    genes = []

    for part in parts:
        gene = part.strip()
        if not gene:
            continue
        if gene.lower() in SKIP_VALUES:
            continue
        if len(gene) > 100:
            continue
        genes.append(gene)

    return genes


class Command(BaseCommand):
    help = "Build obs table previews and target gene index from h5ad files."

    def add_arguments(self, parser):
        parser.add_argument(
            "--obs-table-dir",
            default=str(Path.cwd() / "data" / "obs_tables"),
        )
        parser.add_argument("--rows", type=int, default=100)

    def handle(self, *args, **options):
        obs_table_dir = Path(options["obs_table_dir"])
        obs_table_dir.mkdir(parents=True, exist_ok=True)

        preview_rows = options["rows"]

        total = Dataset.objects.count()
        success = 0
        failed = 0

        for dataset in Dataset.objects.all().order_by("id"):
            file_path = Path(dataset.file_path)

            if not file_path.exists():
                failed += 1
                self.stdout.write(
                    self.style.WARNING(f"[missing file] {dataset.name}: {file_path}")
                )
                continue

            self.stdout.write(f"[reading] {dataset.name}")

            try:
                adata = ad.read_h5ad(file_path, backed="r")

                obs_head = adata.obs.head(preview_rows).copy()
                obs_table_path = obs_table_dir / f"{file_path.stem}_obs_head.csv"
                obs_head.to_csv(obs_table_path, index=True)

                dataset.obs_table_path = str(obs_table_path)
                dataset.save(update_fields=["obs_table_path", "updated_at"])

                DatasetTargetGene.objects.filter(dataset=dataset).delete()

                found_genes = set()

                for col in TARGET_GENE_COLUMNS:
                    if col not in adata.obs.columns:
                        continue

                    values = adata.obs[col].dropna().astype(str).unique()

                    for value in values:
                        for gene in clean_gene_value(value):
                            found_genes.add(gene)

                for gene in sorted(found_genes):
                    DatasetTargetGene.objects.get_or_create(
                        dataset=dataset,
                        gene_name=gene,
                    )

                success += 1
                self.stdout.write(
                    self.style.SUCCESS(
                        f"[ok] {dataset.name}: obs preview saved, {len(found_genes)} genes indexed"
                    )
                )

                adata.file.close()

            except Exception as exc:
                failed += 1
                self.stdout.write(
                    self.style.ERROR(f"[failed] {dataset.name}: {exc}")
                )

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(f"Done. total={total}, success={success}, failed={failed}"))
