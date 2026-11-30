from datetime import timedelta

from django.db import connection
from django.db.models import Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuditorOrAdmin, IsTechnicianOrAdmin
from warehouse.models import (
    DailyOccupancySnapshot,
    MovementLog,
    Pallet,
    Shuttle,
    StorageLocation,
)
from warehouse.serializers import (
    ActivePalletSerializer,
    LoadPalletInputSerializer,
    MovementLogSerializer,
    ShuttleSerializer,
    StorageLocationSerializer,
    UnloadPalletInputSerializer,
)
from warehouse.services import (
    TOTAL_STORAGE_SLOTS,
    WarehouseOperationError,
    load_pallet,
    unload_pallet,
)

# Fallback data for the case where no historical data is available.
FALLBACK_HISTORY_OCCUPIED = [11, 13, 14, 12, 16, 15]


class HealthCheckView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        connection.ensure_connection()
        return Response({"status": "ok"}, status=status.HTTP_200_OK)


class WarehouseMapView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        locations = StorageLocation.objects.select_related(
            "active_pallet",
            "active_pallet__loaded_by",
        ).order_by("row", "col")

        serialized = StorageLocationSerializer(locations, many=True).data
        occupied_count = sum(1 for item in serialized if item["state"] == "OCCUPIED")
        free_count = TOTAL_STORAGE_SLOTS - occupied_count

        return Response(
            {
                "locations": serialized,
                "summary": {
                    "total_storage_slots": TOTAL_STORAGE_SLOTS,
                    "occupied_count": occupied_count,
                    "free_count": free_count,
                    "transfer_point": "A1",
                },
                "server_time": timezone.now().isoformat(),
            }
        )


class LoadPalletView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = LoadPalletInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            pallet = load_pallet(
                pallet_number=data["pallet_number"],
                barcode=data["barcode"],
                item_name=data["item_name"],
                quantity=data["quantity"],
                destination_code=data["destination"],
                user=request.user,
            )
        except WarehouseOperationError as exc:
            return Response({"detail": exc.message}, status=exc.status_code)

        return Response(
            {
                "detail": f"Pallet {pallet.pallet_number} transferred from A1 to {pallet.location_id}.",
                "pallet": ActivePalletSerializer(pallet).data,
            },
            status=status.HTTP_201_CREATED,
        )


class UnloadPalletView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = UnloadPalletInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        loc_code = serializer.validated_data["location"]

        try:
            pallet = unload_pallet(location_code=loc_code, user=request.user)
        except WarehouseOperationError as exc:
            return Response({"detail": exc.message}, status=exc.status_code)

        return Response(
            {
                "detail": f"Pallet {pallet.pallet_number} returned from {loc_code} to A1 and removed from stock.",
                "pallet_number": pallet.pallet_number,
                "location": loc_code,
            },
            status=status.HTTP_200_OK,
        )


class ShuttleStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        shuttle = Shuttle.objects.order_by("id").first()
        if shuttle is None:
            return Response(
                {"detail": "No shuttle record found in database."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(ShuttleSerializer(shuttle).data)


class AuditorDashboardView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        active_pallets = (
            Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
            .select_related("location", "loaded_by")
            .order_by("location__row", "location__col")
        )
        occupied_count = active_pallets.count()
        free_count = TOTAL_STORAGE_SLOTS - occupied_count
        total_units = active_pallets.aggregate(total=Sum("quantity"))["total"] or 0
        occupancy_rate = round((occupied_count / TOTAL_STORAGE_SLOTS) * 100, 1)

        today = timezone.localdate()
        six_days_ago = today - timedelta(days=6)
        snapshots = {
            snap.date: snap
            for snap in DailyOccupancySnapshot.objects.filter(
                date__gte=six_days_ago,
                date__lt=today,
            )
        }

        history = []
        for offset in range(6, 0, -1):
            day = today - timedelta(days=offset)
            snap = snapshots.get(day)
            occ = (
                snap.occupied_count
                if snap
                else FALLBACK_HISTORY_OCCUPIED[
                    day.toordinal() % len(FALLBACK_HISTORY_OCCUPIED)
                ]
            )
            history.append(
                {
                    "date": day.isoformat(),
                    "occupied": occ,
                    "free": TOTAL_STORAGE_SLOTS - occ,
                    "is_live": False,
                    "is_synthetic": snap.is_synthetic if snap else True,
                }
            )

        # Day 7 (Today) is always computed live so the chart agrees with current KPIs
        history.append(
            {
                "date": today.isoformat(),
                "occupied": occupied_count,
                "free": free_count,
                "is_live": True,
                "is_synthetic": False,
            }
        )

        recent_movements = (
            MovementLog.objects.select_related("pallet", "performed_by")
            .order_by("-created_at")[:20]
        )

        return Response(
            {
                "summary": {
                    "total_storage_slots": TOTAL_STORAGE_SLOTS,
                    "occupied_count": occupied_count,
                    "free_count": free_count,
                    "occupancy_rate": occupancy_rate,
                    "total_units": total_units,
                },
                "history": history,
                "history_definition": (
                    "Past 6 days (T-6 to T-1) show seeded end-of-day occupancy snapshots out of 24 storage slots; "
                    "today reflects live warehouse stock."
                ),
                "active_pallets": ActivePalletSerializer(active_pallets, many=True).data,
                "recent_movements": MovementLogSerializer(recent_movements, many=True).data,
            }
        )