from django.db import IntegrityError, transaction
from django.utils import timezone


from warehouse.models import (
    DailyOccupancySnapshot,
    MovementLog,
    Pallet,
    Shuttle,
    StorageLocation,
)

TOTAL_STORAGE_SLOTS = 24

# This function is called after every load/unload operation to ensure 
# that the daily snapshot of warehouse occupancy is up-to-date.
def _sync_today_snapshot() -> None:
    today = timezone.localdate()
    occupied = Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count()
    DailyOccupancySnapshot.objects.update_or_create(
        date=today,
        defaults={
            "occupied_count": occupied,
            "free_count": TOTAL_STORAGE_SLOTS - occupied,
            "is_synthetic": False,
        },
    )


class WarehouseOperationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@transaction.atomic
def load_pallet(
    *,
    pallet_number: str,
    barcode: str,
    item_name: str,
    quantity: int,
    destination_code: str,
    user,
) -> Pallet:
    code = destination_code.strip().upper()
    location = StorageLocation.objects.select_for_update().filter(code=code).first()
    if location is None:
        raise WarehouseOperationError(f"Unknown location '{code}'.", status_code=400)

    if location.is_transfer_point:
        raise WarehouseOperationError(
            "Location A1 is the transfer point and cannot store pallets.",
            status_code=400,
        )

    if Pallet.objects.filter(location=location, status=Pallet.Status.IN_STOCK).exists():
        raise WarehouseOperationError(
            f"Location {code} is already occupied.",
            status_code=409,
        )

    if Pallet.objects.filter(
        pallet_number=pallet_number,
        status=Pallet.Status.IN_STOCK,
    ).exists():
        raise WarehouseOperationError(
            f"Pallet '{pallet_number}' is already in warehouse stock.",
            status_code=409,
        )

    try:
        pallet = Pallet.objects.create(
            pallet_number=pallet_number,
            barcode=barcode,
            item_name=item_name,
            quantity=quantity,
            status=Pallet.Status.IN_STOCK,
            location=location,
            loaded_by=user,
        )
    except IntegrityError as exc:
        raise WarehouseOperationError(
            "Location or pallet number conflict occurred. Refresh and try again.",
            status_code=409,
        ) from exc

    MovementLog.objects.create(
        pallet=pallet,
        action=MovementLog.Action.LOAD,
        from_location="A1",
        to_location=location.code,
        performed_by=user,
    )
    _sync_today_snapshot()

    Shuttle.objects.update(updated_at=timezone.now())

    return pallet


@transaction.atomic
def unload_pallet(*, location_code: str, user) -> Pallet:
    code = location_code.strip().upper()
    location = StorageLocation.objects.select_for_update().filter(code=code).first()
    if location is None:
        raise WarehouseOperationError(f"Unknown location '{code}'.", status_code=400)

    if location.is_transfer_point:
        raise WarehouseOperationError(
            "Location A1 is the transfer point and does not hold stored pallets.",
            status_code=400,
        )

    pallet = (
        Pallet.objects.select_for_update()
        .filter(location=location, status=Pallet.Status.IN_STOCK)
        .first()
    )
    if pallet is None:
        raise WarehouseOperationError(
            f"Location {code} is already empty.",
            status_code=409,
        )

    pallet.location = None
    pallet.status = Pallet.Status.UNLOADED
    pallet.unloaded_at = timezone.now()
    pallet.unloaded_by = user
    pallet.save(update_fields=["location", "status", "unloaded_at", "unloaded_by"])

    MovementLog.objects.create(
        pallet=pallet,
        action=MovementLog.Action.UNLOAD,
        from_location=code,
        to_location="A1",
        performed_by=user,
    )
    _sync_today_snapshot()

    Shuttle.objects.update(updated_at=timezone.now())

    return pallet