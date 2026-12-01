from django.db import models


class CellType(models.Model):
    name = models.CharField(max_length=255, unique=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name


class Dataset(models.Model):
    name = models.CharField(max_length=255, unique=True)
    cell_type = models.ForeignKey(CellType, on_delete=models.CASCADE)
    target_gene_summary = models.CharField(max_length=255, blank=True)
    data_category = models.CharField(max_length=100)
    data_dimension = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    file_path = models.TextField()
    file_size = models.CharField(max_length=50, blank=True)
    obs_preview_path = models.TextField(blank=True)
    obs_table_path = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class DatasetTargetGene(models.Model):
    dataset = models.ForeignKey(
        Dataset,
        on_delete=models.CASCADE,
        related_name="target_genes",
    )
    gene_name = models.CharField(max_length=100)

    class Meta:
        unique_together = ("dataset", "gene_name")

    def __str__(self):
        return f"{self.dataset.name}: {self.gene_name}"


class DiseaseType(models.Model):
    name = models.CharField(max_length=200, unique=True)
    disease_group = models.CharField(max_length=100, default="Other")

    class Meta:
        ordering = ["disease_group", "name"]

    def __str__(self):
        return self.name


class DatasetBiologicalAnnotation(models.Model):
    dataset = models.OneToOneField(
        Dataset,
        related_name="biological_annotation",
        on_delete=models.CASCADE,
    )
    context_type = models.CharField(max_length=100, blank=True, default="")
    context_name = models.CharField(max_length=255, blank=True, default="")
    study_design = models.CharField(max_length=255, blank=True, default="")
    diseases = models.ManyToManyField(
        DiseaseType,
        related_name="dataset_annotations",
        blank=True,
    )
    cell_types = models.ManyToManyField(
        CellType,
        related_name="dataset_annotations",
        blank=True,
    )

    class Meta:
        ordering = ["dataset__name"]

    def __str__(self):
        return f"Biological annotation for {self.dataset.name}"

