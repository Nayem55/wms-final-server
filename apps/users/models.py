from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.core.models import SoftDeleteModel


class User(AbstractUser, SoftDeleteModel):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        WH = "WH", "Warehouse"
        ASM = "ASM", "ASM"
        RSM = "RSM", "RSM"
        SOM = "SOM", "SOM"
        SO = "SO", "SO"

    phone_number = models.CharField(max_length=32, unique=True)
    avatar = models.URLField(blank=True, default="")
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.WH)
    outlet = models.CharField(max_length=255, blank=True, default="")
    zone = models.CharField(max_length=255, blank=True, default="")
    group = models.CharField(max_length=255, blank=True, default="")
    asm = models.CharField(max_length=255, blank=True, default="")
    rsm = models.CharField(max_length=255, blank=True, default="")
    som = models.CharField(max_length=255, blank=True, default="")

    USERNAME_FIELD = "phone_number"
    REQUIRED_FIELDS = ["username"]

    class Meta:
        ordering = ["-date_joined"]

    def __str__(self):
        return self.phone_number
