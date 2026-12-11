from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user model with unique username and unique email."""

    email = models.EmailField("email address", unique=True, blank=True)

    def __str__(self):
        return self.username
