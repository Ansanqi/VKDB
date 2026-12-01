from django.contrib import admin
from .models import ModelPrediction, VirtualKOTask


class ModelPredictionInline(admin.TabularInline):
    model = ModelPrediction
    extra = 0
    fields = ("model_display_name", "status")
    readonly_fields = fields


@admin.register(VirtualKOTask)
class VirtualKOTaskAdmin(admin.ModelAdmin):
    list_display = (
        "dataset_name",
        "disease_name",
        "target_gene",
        "created_at",
    )
    search_fields = (
        "dataset_name",
        "disease_name",
        "target_gene",
    )
    inlines = [ModelPredictionInline]


@admin.register(ModelPrediction)
class ModelPredictionAdmin(admin.ModelAdmin):
    list_display = (
        "task",
        "model_display_name",
        "status",
    )
    list_filter = ("model_display_name", "status")
    search_fields = (
        "task__dataset_name",
        "task__target_gene",
    )
