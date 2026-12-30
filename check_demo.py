"""Read-only checks for the local example, using Django's in-process HTTP client."""
import os
from pathlib import Path

import django
from django.conf import settings
from django.test import Client

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from datasets.models import Dataset, DatasetTargetGene
from predictions.models import ModelPrediction, VirtualKOTask

if settings.HTTPS or Path(settings.DATABASES["default"]["NAME"]).resolve() != ROOT / "data/demo/demo.sqlite3":
    raise SystemExit("Run this check in a demo checkout.")
dataset = Dataset.objects.get(name="DEMO_K562")
DatasetTargetGene.objects.get(dataset=dataset, gene_name="DEMO1")
task = VirtualKOTask.objects.get(dataset_name=dataset.name, target_gene="DEMO1")
pred = ModelPrediction.objects.get()
if len(pred.top_changed_genes) != 2:
    raise RuntimeError("Expected two response genes")
client = Client(HTTP_HOST="localhost")
for path, marker in [
    ("/", b"VKDB"), ("/help/", b"VKDB"), ("/data/", b"VKDB"),
    ("/datasets/search/?target_gene=DEMO1", b"DEMO_K562"),
    (f"/datasets/{dataset.pk}/", b"DEMO_K562"),
    (f"/datasets/{dataset.pk}/download/", b"\x89HDF"),
    ("/predictions/?dataset_name=DEMO_K562&target_gene=DEMO1", b"RESP_A"),
    (f"/predictions/download/{pred.pk}/top-genes/", b"RESP_B"),
    (f"/predictions/download/{pred.pk}/metrics/", b"synthetic"),
]:
    response = client.get(path)
    try:
        data = b"".join(response.streaming_content) if response.streaming else response.content
        if response.status_code != 200 or marker not in data:
            raise RuntimeError(f"Unexpected response for {path} (HTTP {response.status_code})")
        print("OK", path)
    finally:
        response.close()
for css in ["datasets/styles.css", "predictions/explorer.css"]:
    if not (Path(settings.STATIC_ROOT) / css).is_file():
        raise RuntimeError(f"Missing stylesheet {css}")
print("All demo checks passed.")
