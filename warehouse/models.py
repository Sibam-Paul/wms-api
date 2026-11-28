from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class StorageLocation(models.Model):
    code = models.CharField(max_length=2, primary_key=True)  # A1..E5
    col = models.CharField(max_length=1)  # A..E
    row = models.PositiveSmallIntegerField()  # 1..5
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "col"]

    def __str__(self) -> str:
        kind = "Transfer" if self.is_transfer_point else "Storage"
        return f"{self.code} ({kind})"


class Pallet(models.Model):
    class Status(models.TextChoices):
        IN_STOCK = "IN_STOCK", "In Stock"
        UNLOADED = "UNLOADED", "Unloaded"

    pallet_number = models.CharField(max_length=64)
    barcode = models.CharField(max_length=128)
    item_name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.IN_STOCK,
        db_index=True,
    )
    location = models.OneToOneField(
        StorageLocation,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="active_pallet",
    )
    loaded_at = models.DateTimeField(auto_now_add=True)
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loaded_pallets",
    )
    unloaded_at = models.DateTimeField(null=True, blank=True)
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unloaded_pallets",
    )

    class Meta:
        ordering = ["-loaded_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["pallet_number"],
                condition=models.Q(status="IN_STOCK"),
                name="unique_active_pallet_number",
            ),
        ]

    def __str__(self) -> str:
        loc = self.location_id or "UNLOADED"
        return f"{self.pallet_number} @ {loc}"


class Shuttle(models.Model):
    class Status(models.TextChoices):
        IDLE = "IDLE", "Idle"
        ACTIVE = "ACTIVE", "Active"
        CHARGING = "CHARGING", "Charging"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.IDLE,
    )
    battery_percentage = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.identifier} ({self.status}, {self.battery_percentage}%)"


class MovementLog(models.Model):
    class Action(models.TextChoices):
        LOAD = "LOAD", "Load"
        UNLOAD = "UNLOAD", "Unload"

    pallet = models.ForeignKey(
        Pallet,
        on_delete=models.CASCADE,
        related_name="movements",
    )
    action = models.CharField(max_length=10, choices=Action.choices)
    from_location = models.CharField(max_length=2)
    to_location = models.CharField(max_length=2)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="warehouse_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.action} {self.pallet.pallet_number}: {self.from_location} -> {self.to_location}"


class DailyOccupancySnapshot(models.Model):
    date = models.DateField(unique=True)
    occupied_count = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(24)],
    )
    free_count = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(24)],
    )
    is_synthetic = models.BooleanField(default=False)

    class Meta:
        ordering = ["date"]

    def __str__(self) -> str:
        return f"{self.date}: {self.occupied_count}/24 occupied"