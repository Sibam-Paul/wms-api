import os
from datetime import date, timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from warehouse.models import DailyOccupancySnapshot, MovementLog, Pallet
from warehouse.views import FALLBACK_HISTORY_OCCUPIED


class WarehouseAPITestCase(APITestCase):
    def setUp(self):
        env_vars = {
            "EVAL_ADMIN_USERNAME": "test_admin",
            "EVAL_ADMIN_PASSWORD": "AdminPassword123!",
            "EVAL_AUDITOR_USERNAME": "test_auditor",
            "EVAL_AUDITOR_PASSWORD": "AuditorPassword123!",
            "EVAL_TECHNICIAN_USERNAME": "test_tech",
            "EVAL_TECHNICIAN_PASSWORD": "TechPassword123!",
        }
        with patch.dict(os.environ, env_vars, clear=False):
            call_command("seed_demo")

    def _auth_headers(self, username: str, password: str) -> dict[str, str]:
        resp = self.client.post(
            "/api/auth/login/",
            {"username": username, "password": password},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        return {"HTTP_AUTHORIZATION": f"Bearer {resp.data['access']}"}

    def test_health_endpoint_is_public(self):
        resp = self.client.get("/health/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "ok")

    def test_rbac_enforcement_across_roles(self):
        auditor_hdr = self._auth_headers("test_auditor", "AuditorPassword123!")
        tech_hdr = self._auth_headers("test_tech", "TechPassword123!")
        admin_hdr = self._auth_headers("test_admin", "AdminPassword123!")

        # Auditor is read-only and cannot access load, unload, or user admin
        self.assertEqual(
            self.client.post(
                "/api/warehouse/load/",
                {
                    "pallet_number": "PLT-999",
                    "barcode": "999",
                    "item_name": "Test",
                    "quantity": 5,
                    "destination": "E5",
                },
                format="json",
                **auditor_hdr,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get("/api/users/", **auditor_hdr).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get("/api/dashboard/auditor/", **auditor_hdr).status_code,
            status.HTTP_200_OK,
        )

        # Technician cannot view auditor dashboard or manage users
        self.assertEqual(
            self.client.get("/api/dashboard/auditor/", **tech_hdr).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get("/api/users/", **tech_hdr).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Admin can access everything
        self.assertEqual(
            self.client.get("/api/dashboard/auditor/", **admin_hdr).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get("/api/users/", **admin_hdr).status_code,
            status.HTTP_200_OK,
        )

    def test_load_inspect_and_unload_workflow(self):
        tech_hdr = self._auth_headers("test_tech", "TechPassword123!")

        load_resp = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-2050",
                "barcode": "890000002050",
                "item_name": "Stepper Driver",
                "quantity": 15,
                "destination": "E5",
            },
            format="json",
            **tech_hdr,
        )
        self.assertEqual(load_resp.status_code, status.HTTP_201_CREATED)

        map_resp = self.client.get("/api/warehouse/map/", **tech_hdr)
        self.assertEqual(map_resp.data["summary"]["occupied_count"], 9)
        e5 = next(loc for loc in map_resp.data["locations"] if loc["code"] == "E5")
        self.assertEqual(e5["state"], "OCCUPIED")
        self.assertEqual(e5["pallet"]["pallet_number"], "PLT-2050")

        unload_resp = self.client.post(
            "/api/warehouse/unload/",
            {"location": "E5"},
            format="json",
            **tech_hdr,
        )
        self.assertEqual(unload_resp.status_code, status.HTTP_200_OK)

        map_after = self.client.get("/api/warehouse/map/", **tech_hdr)
        self.assertEqual(map_after.data["summary"]["occupied_count"], 8)
        self.assertEqual(
            MovementLog.objects.filter(pallet__pallet_number="PLT-2050").count(),
            2,
        )

    def test_warehouse_safeguards(self):
        tech_hdr = self._auth_headers("test_tech", "TechPassword123!")

        # Cannot load into transfer point A1
        resp_a1 = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-A1",
                "barcode": "111",
                "item_name": "Invalid",
                "quantity": 1,
                "destination": "A1",
            },
            format="json",
            **tech_hdr,
        )
        self.assertEqual(resp_a1.status_code, status.HTTP_400_BAD_REQUEST)

        # Cannot load into already occupied A2
        resp_occ = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-CONFLICT",
                "barcode": "222",
                "item_name": "Conflict",
                "quantity": 1,
                "destination": "A2",
            },
            format="json",
            **tech_hdr,
        )
        self.assertEqual(resp_occ.status_code, status.HTTP_409_CONFLICT)

        # Cannot unload empty slot E5
        resp_empty = self.client.post(
            "/api/warehouse/unload/",
            {"location": "E5"},
            format="json",
            **tech_hdr,
        )
        self.assertEqual(resp_empty.status_code, status.HTTP_409_CONFLICT)

    def test_auditor_dashboard_today_matches_live_stock(self):
        auditor_hdr = self._auth_headers("test_auditor", "AuditorPassword123!")
        resp = self.client.get("/api/dashboard/auditor/", **auditor_hdr)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data["history"]), 7)
        today_bar = resp.data["history"][-1]
        self.assertTrue(today_bar["is_live"])
        self.assertEqual(today_bar["occupied"], resp.data["summary"]["occupied_count"])
        self.assertEqual(today_bar["occupied"] + today_bar["free"], 24)

    def test_admin_user_lifecycle_and_immediate_revocation(self):
        admin_hdr = self._auth_headers("test_admin", "AdminPassword123!")

        create_resp = self.client.post(
            "/api/users/",
            {
                "username": "temp_worker",
                "password": "WorkerPassword123!",
                "role": User.Role.TECHNICIAN,
            },
            format="json",
            **admin_hdr,
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        user_id = create_resp.data["id"]

        worker_hdr = self._auth_headers("temp_worker", "WorkerPassword123!")
        self.assertEqual(
            self.client.get("/api/auth/me/", **worker_hdr).status_code,
            status.HTTP_200_OK,
        )

        # Revoke access
        revoke_resp = self.client.delete(f"/api/users/{user_id}/", **admin_hdr)
        self.assertEqual(revoke_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(revoke_resp.data["is_active"])

        # Existing JWT is rejected immediately
        self.assertEqual(
            self.client.get("/api/auth/me/", **worker_hdr).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Admin cannot revoke self
        me_id = self.client.get("/api/auth/me/", **admin_hdr).data["id"]
        self.assertEqual(
            self.client.delete(f"/api/users/{me_id}/", **admin_hdr).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_load_and_unload_sync_daily_occupancy_snapshot(self):
        tech_hdr = self._auth_headers("test_tech", "TechPassword123!")
        today = timezone.localdate()

        load_resp = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-SNAP-1",
                "barcode": "890000009001",
                "item_name": "Snapshot Sensor",
                "quantity": 5,
                "destination": "E5",
            },
            format="json",
            **tech_hdr,
        )
        self.assertEqual(load_resp.status_code, status.HTTP_201_CREATED)

        snap = DailyOccupancySnapshot.objects.get(date=today)
        self.assertEqual(snap.occupied_count, 9)
        self.assertEqual(snap.free_count, 15)
        self.assertFalse(snap.is_synthetic)

        unload_resp = self.client.post(
            "/api/warehouse/unload/",
            {"location": "E5"},
            format="json",
            **tech_hdr,
        )
        self.assertEqual(unload_resp.status_code, status.HTTP_200_OK)

        snap.refresh_from_db()
        self.assertEqual(snap.occupied_count, 8)
        self.assertEqual(snap.free_count, 16)
        self.assertFalse(snap.is_synthetic)

    def test_auditor_dashboard_uses_date_keyed_fallback_for_missing_days(self):
        auditor_hdr = self._auth_headers("test_auditor", "AuditorPassword123!")
        DailyOccupancySnapshot.objects.all().delete()

        base_day = timezone.localdate()
        future_day_1 = base_day + timedelta(days=10)
        future_day_2 = base_day + timedelta(days=12)

        with patch("warehouse.views.timezone.localdate", return_value=future_day_1):
            resp1 = self.client.get("/api/dashboard/auditor/", **auditor_hdr)
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)
        bars1 = {item["date"]: item for item in resp1.data["history"][:-1]}

        with patch("warehouse.views.timezone.localdate", return_value=future_day_2):
            resp2 = self.client.get("/api/dashboard/auditor/", **auditor_hdr)
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        bars2 = {item["date"]: item for item in resp2.data["history"][:-1]}

        shared_dates = set(bars1).intersection(bars2)
        self.assertGreater(len(shared_dates), 0)
        for iso_day in shared_dates:
            self.assertEqual(bars1[iso_day]["occupied"], bars2[iso_day]["occupied"])
            self.assertTrue(bars1[iso_day]["is_synthetic"])
            parsed_day = date.fromisoformat(iso_day)
            expected_occ = FALLBACK_HISTORY_OCCUPIED[
                parsed_day.toordinal() % len(FALLBACK_HISTORY_OCCUPIED)
            ]
            self.assertEqual(bars1[iso_day]["occupied"], expected_occ)
            self.assertEqual(bars1[iso_day]["occupied"] + bars1[iso_day]["free"], 24)

        # Saved real snapshots (e.g. yesterday's live activity) take precedence over fallback
        yesterday = future_day_1 - timedelta(days=1)
        DailyOccupancySnapshot.objects.create(
            date=yesterday,
            occupied_count=19,
            free_count=5,
            is_synthetic=False,
        )
        with patch("warehouse.views.timezone.localdate", return_value=future_day_1):
            resp3 = self.client.get("/api/dashboard/auditor/", **auditor_hdr)
        self.assertEqual(resp3.status_code, status.HTTP_200_OK)
        yesterday_bar = next(item for item in resp3.data["history"] if item["date"] == yesterday.isoformat())
        self.assertEqual(yesterday_bar["occupied"], 19)
        self.assertEqual(yesterday_bar["free"], 5)
        self.assertFalse(yesterday_bar["is_synthetic"])
        self.assertFalse(yesterday_bar["is_live"])