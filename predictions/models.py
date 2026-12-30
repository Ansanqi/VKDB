from django.db import models


class VirtualKOTask(models.Model):
    dataset_name = models.CharField(
        max_length=100, db_index=True
    )
    disease_name = models.CharField(
        max_length=200, blank=True
    )
    context_type = models.CharField(
        max_length=100, default="", blank=True
    )
    context_name = models.CharField(
        max_length=255, default="", blank=True
    )
    biological_process = models.CharField(
        max_length=255, default="", blank=True
    )
    cell_type = models.CharField(
        max_length=255, default="", blank=True
    )
    study_design = models.CharField(
        max_length=255, default="", blank=True
    )
    background_condition = models.CharField(
        max_length=255, default="", blank=True
    )
    prediction_enabled = models.BooleanField(default=True)
    validation_enabled = models.BooleanField(default=False)
    qc_status = models.CharField(
        max_length=50, default="", blank=True
    )
    source_file = models.TextField(default="", blank=True)
    prediction_root = models.TextField(default="", blank=True)

    target_gene = models.CharField(
        max_length=100, db_index=True
    )
    consensus_metrics = models.JSONField(
        default=dict, blank=True
    )
    agreement_metrics = models.JSONField(
        default=list, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["dataset_name", "target_gene"],
                name="unique_virtual_ko_task",
            )
        ]
        ordering = ["dataset_name", "target_gene"]

    def __str__(self):
        return f"{self.dataset_name} / {self.target_gene}"


class ModelPrediction(models.Model):
    task = models.ForeignKey(
        VirtualKOTask,
        related_name="model_predictions",
        on_delete=models.CASCADE,
    )
    model_key = models.CharField(max_length=50)
    model_display_name = models.CharField(max_length=100)
    status = models.CharField(max_length=30, default="unknown")
    metrics = models.JSONField(default=dict, blank=True)
    top_changed_genes = models.JSONField(default=list, blank=True)

    metrics_path = models.TextField(blank=True)
    whole_dataset_path = models.TextField(blank=True)
    celltype_path = models.TextField(blank=True)
    top_genes_path = models.TextField(blank=True)
    summary_arrays_path = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["task", "model_key"],
                name="unique_model_prediction",
            )
        ]
        ordering = ["model_key"]

    def __str__(self):
        return (
            f"{self.task.dataset_name} / "
            f"{self.task.target_gene} / "
            f"{self.model_display_name}"
        )
