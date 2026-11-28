import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from warehouse.models import (
    DailyOccupancySnapshot,
    MovementLog,
    Pallet,
    Shuttle,
    StorageLocation,
)

User = get_user_model()

COLS = ("A", "B", "C", "D", "E")
ROWS = (1, 2, 3, 4, 5)
TOTAL_STORAGE_SLOTS = 24

# Deterministic 6-day historical occupancy (T-6 through T-1)
SYNTHETIC_HISTORY_OCCUPIED = [11, 13, 14, 12, 16, 15]

# Initial starter stock (leaves plenty of free slots for Playwright tests)
STARTER_PALLETS = [
    ("PLT-1001", "8901000001001", "Hydraulic Valve Assembly", 24, "A2"),
    ("PLT-1002", "8901000001002", "Industrial Servo Motor", 12, "B1"),
    ("PLT-1003", "8901000001003", "Precision Ball Bearings (Box)", 150, "B3"),
    ("PLT-1004", "8901000001004", "Optical Proximity Sensors", 80, "C2"),
    ("PLT-1005", "8901000001005", "PLC Control Module", 18, "C4"),
    ("PLT-1006", "8901000001006", "Copper Winding Spools", 40, "D1"),
    ("PLT-1007", "8901000001007", "Pneumatic Actuator Kit", 30, "D5"),
    ("PLT-1008", "8901000001008", "Safety Relay Pack", 65, "E3"),
]

DEMO_ROLE_ENVS = (
    ("EVAL_ADMIN_USERNAME", "EVAL_ADMIN_PASSWORD", User.Role.ADMIN),
    ("EVAL_AUDITOR_USERNAME", "EVAL_AUDITOR_PASSWORD", User.Role.AUDITOR),
    ("EVAL_TECHNICIAN_USERNAME", "EVAL_TECHNICIAN_PASSWORD", User.Role.TECHNICIAN),
)


class Command(BaseCommand):
    help = "Idempotently seed warehouse grid, shuttle, history, demo users, and starter stock."

    @transaction.atomic
    def handle(self, *args, **options):
        self._seed_locations()
        self._seed_shuttle()
        seeded_users = self._seed_demo_users()
        self._seed_starter_pallets(seeded_users.get(User.Role.TECHNICIAN))
        self._seed_history()
        self.stdout.write(self.style.SUCCESS("seed_demo completed cleanly."))

    def _seed_locations(self):
        for row in ROWS:
            for col in COLS:
                code = f"{col}{row}"
                StorageLocation.objects.get_or_create(
                    code=code,
                    defaults={
                        "col": col,
                        "row": row,
                        "is_transfer_point": code == "A1",
                    },
                )

    def _seed_shuttle(self):
        Shuttle.objects.get_or_create(
            identifier="SH-01",
            defaults={
                "status": Shuttle.Status.IDLE,
                "battery_percentage": 87,
            },
        )

    def _seed_demo_users(self) -> dict[str, User]:
        seeded: dict[str, User] = {}
        for user_env, pass_env, role in DEMO_ROLE_ENVS:
            username = os.environ.get(user_env, "").strip()
            password = os.environ.get(pass_env, "")

            if not username or not password:
                self.stderr.write(
                    self.style.WARNING(
                        f"Skipping {role} demo account: {user_env} and/or {pass_env} not set."
                    )
                )
                continue

            is_admin = role == User.Role.ADMIN
            user, _ = User.objects.update_or_create(
                username=username,
                defaults={
                    "role": role,
                    "is_active": True,
                    "is_staff": is_admin,
                    "is_superuser": is_admin,
                },
            )
            user.set_password(password)
            user.save(update_fields=["password"])
            seeded[role] = user

        return seeded

    def _seed_starter_pallets(self, technician_user):
        # Only seed starter stock on a fresh database so repeated runs never
        # duplicate pallets or overwrite live/non-demo warehouse changes.
        if Pallet.objects.exists():
            return

        for pallet_number, barcode, item_name, quantity, loc_code in STARTER_PALLETS:
            location = StorageLocation.objects.get(code=loc_code)
            pallet = Pallet.objects.create(
                pallet_number=pallet_number,
                barcode=barcode,
                item_name=item_name,
                quantity=quantity,
                status=Pallet.Status.IN_STOCK,
                location=location,
                loaded_by=technician_user,
            )
            MovementLog.objects.create(
                pallet=pallet,
                action=MovementLog.Action.LOAD,
                from_location="A1",
                to_location=loc_code,
                performed_by=technician_user,
            )

    def _seed_history(self):
        today = timezone.localdate()
        for offset, occupied in enumerate(SYNTHETIC_HISTORY_OCCUPIED):
            snapshot_date = today - timedelta(days=6 - offset)
            DailyOccupancySnapshot.objects.get_or_create(
                date=snapshot_date,
                defaults={
                    "occupied_count": occupied,
                    "free_count": TOTAL_STORAGE_SLOTS - occupied,
                    "is_synthetic": True,
                },
            )