from rest_framework import serializers

from warehouse.models import MovementLog, Pallet, Shuttle, StorageLocation


class ActivePalletSerializer(serializers.ModelSerializer):
    location_code = serializers.CharField(source="location_id", read_only=True)
    loaded_by_username = serializers.SerializerMethodField()

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "status",
            "location_code",
            "loaded_at",
            "loaded_by_username",
        ]

    def get_loaded_by_username(self, obj: Pallet) -> str | None:
        return obj.loaded_by.username if obj.loaded_by else None


class StorageLocationSerializer(serializers.ModelSerializer):
    state = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = StorageLocation
        fields = ["code", "col", "row", "is_transfer_point", "state", "pallet"]

    def _get_active_pallet(self, obj: StorageLocation):
        try:
            pallet = obj.active_pallet
        except Pallet.DoesNotExist:
            return None
        return pallet if pallet and pallet.status == Pallet.Status.IN_STOCK else None

    def get_state(self, obj: StorageLocation) -> str:
        if obj.is_transfer_point:
            return "TRANSFER"
        return "OCCUPIED" if self._get_active_pallet(obj) is not None else "FREE"

    def get_pallet(self, obj: StorageLocation):
        pallet = self._get_active_pallet(obj)
        if pallet is None:
            return None
        return ActivePalletSerializer(pallet).data


class LoadPalletInputSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(max_length=64)
    barcode = serializers.CharField(max_length=128)
    item_name = serializers.CharField(max_length=255)
    quantity = serializers.IntegerField(min_value=1)
    destination = serializers.CharField(max_length=2)

    def validate_pallet_number(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Pallet number is required.")
        return cleaned

    def validate_barcode(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Barcode is required.")
        return cleaned

    def validate_item_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Item name is required.")
        return cleaned

    def validate_destination(self, value: str) -> str:
        return value.strip().upper()


class UnloadPalletInputSerializer(serializers.Serializer):
    location = serializers.CharField(max_length=2)

    def validate_location(self, value: str) -> str:
        return value.strip().upper()


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_percentage", "updated_at"]


class MovementLogSerializer(serializers.ModelSerializer):
    pallet_number = serializers.CharField(source="pallet.pallet_number", read_only=True)
    item_name = serializers.CharField(source="pallet.item_name", read_only=True)
    performed_by_username = serializers.SerializerMethodField()

    class Meta:
        model = MovementLog
        fields = [
            "id",
            "pallet_number",
            "item_name",
            "action",
            "from_location",
            "to_location",
            "performed_by_username",
            "created_at",
        ]

    def get_performed_by_username(self, obj: MovementLog) -> str | None:
        return obj.performed_by.username if obj.performed_by else None