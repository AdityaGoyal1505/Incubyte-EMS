import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction


@pytest.mark.django_db
class TestUserModel:
    """Tests for the custom User model schema, defaults, and constraints."""

    def test_valid_user_creation(self):
        User = get_user_model()
        user = User.objects.create_user(
            username="alice",
            email="alice@example.com",
            password="StrongPassword123!",
        )

        assert user.pk is not None
        assert user.username == "alice"
        assert user.email == "alice@example.com"

    def test_user_string_representation(self):
        User = get_user_model()
        user = User.objects.create_user(
            username="alice_str",
            email="alice_str@example.com",
            password="StrongPassword123!",
        )

        assert str(user) == "alice_str"

    def test_password_is_stored_hashed(self):
        User = get_user_model()
        raw_password = "StrongPassword123!"
        user = User.objects.create_user(
            username="bob",
            email="bob@example.com",
            password=raw_password,
        )

        assert user.password != raw_password
        assert user.has_usable_password() is True

    def test_correct_password_is_accepted(self):
        User = get_user_model()
        raw_password = "StrongPassword123!"
        user = User.objects.create_user(
            username="carol",
            email="carol@example.com",
            password=raw_password,
        )

        assert user.check_password(raw_password) is True

    def test_incorrect_password_is_rejected(self):
        User = get_user_model()
        user = User.objects.create_user(
            username="dave",
            email="dave@example.com",
            password="StrongPassword123!",
        )

        assert user.check_password("WrongPassword!") is False

    def test_required_username_validation(self):
        User = get_user_model()
        user = User(
            username="",
            email="missing_username@example.com",
            password="StrongPassword123!",
        )

        with pytest.raises(ValidationError) as exc_info:
            user.full_clean()

        assert "username" in exc_info.value.message_dict

    def test_duplicate_username_fails_validation(self):
        User = get_user_model()
        User.objects.create_user(
            username="dup_val_user",
            email="first_val@example.com",
            password="StrongPassword123!",
        )

        duplicate = User(
            username="dup_val_user",
            email="second_val@example.com",
            password="StrongPassword123!",
        )

        with pytest.raises(ValidationError) as exc_info:
            duplicate.full_clean()

        assert "username" in exc_info.value.message_dict

    def test_duplicate_username_is_rejected(self):
        User = get_user_model()
        User.objects.create_user(
            username="duplicate_user",
            email="first@example.com",
            password="StrongPassword123!",
        )

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username="duplicate_user",
                    email="second@example.com",
                    password="StrongPassword123!",
                )

    def test_duplicate_email_fails_validation(self):
        User = get_user_model()
        User.objects.create_user(
            username="email_val_one",
            email="shared_val@example.com",
            password="StrongPassword123!",
        )

        duplicate = User(
            username="email_val_two",
            email="shared_val@example.com",
            password="StrongPassword123!",
        )

        with pytest.raises(ValidationError) as exc_info:
            duplicate.full_clean()

        assert "email" in exc_info.value.message_dict

    def test_duplicate_email_is_rejected(self):
        User = get_user_model()
        User.objects.create_user(
            username="user_one",
            email="shared@example.com",
            password="StrongPassword123!",
        )

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username="user_two",
                    email="shared@example.com",
                    password="StrongPassword123!",
                )

    def test_default_staff_status_is_false(self):
        User = get_user_model()
        user = User.objects.create_user(
            username="regular_user",
            email="regular@example.com",
            password="StrongPassword123!",
        )

        assert user.is_staff is False

    def test_default_active_status_is_true(self):
        User = get_user_model()
        user = User.objects.create_user(
            username="active_user",
            email="active@example.com",
            password="StrongPassword123!",
        )

        assert user.is_active is True
