from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from accounts.models import User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active", "date_joined"]
        read_only_fields = ["id", "date_joined"]


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        return data


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ["id", "username", "password", "role", "is_active"]
        read_only_fields = ["id", "is_active"]

    def validate_username(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or any(ch.isspace() for ch in cleaned):
            raise serializers.ValidationError("Username must not contain whitespace.")
        if User.objects.filter(username__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return cleaned

    def validate_password(self, value: str) -> str:
        if any(ch.isspace() for ch in value):
            raise serializers.ValidationError("Password must not contain whitespace.")
        validate_password(value)
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")
        role = validated_data.get("role", User.Role.AUDITOR)
        is_admin = role == User.Role.ADMIN
        user = User(
            **validated_data,
            is_active=True,
            is_staff=is_admin,
            is_superuser=is_admin,
        )
        user.set_password(password)
        user.save()
        return user


class UserUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["role", "is_active"]

    def validate(self, attrs):
        target: User = self.instance
        request = self.context.get("request")
        new_role = attrs.get("role", target.role)
        new_active = attrs.get("is_active", target.is_active)

        if request and request.user.id == target.id:
            if not new_active:
                raise serializers.ValidationError(
                    {"is_active": "You cannot revoke your own active admin access."}
                )
            if new_role != User.Role.ADMIN:
                raise serializers.ValidationError(
                    {"role": "You cannot demote your own admin role."}
                )

        if target.role == User.Role.ADMIN and target.is_active:
            losing_admin = (new_role != User.Role.ADMIN) or (not new_active)
            if losing_admin:
                other_admins = (
                    User.objects.filter(role=User.Role.ADMIN, is_active=True)
                    .exclude(id=target.id)
                    .count()
                )
                if other_admins == 0:
                    raise serializers.ValidationError(
                        "Cannot demote or deactivate the last active admin."
                    )

        return attrs

    def update(self, instance: User, validated_data):
        role = validated_data.get("role", instance.role)
        instance.role = role
        instance.is_active = validated_data.get("is_active", instance.is_active)
        instance.is_staff = role == User.Role.ADMIN
        instance.is_superuser = role == User.Role.ADMIN
        instance.save(update_fields=["role", "is_active", "is_staff", "is_superuser"])
        return instance


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, min_length=8)

    def validate_password(self, value: str) -> str:
        if any(ch.isspace() for ch in value):
            raise serializers.ValidationError("Password must not contain whitespace.")
        validate_password(value)
        return value