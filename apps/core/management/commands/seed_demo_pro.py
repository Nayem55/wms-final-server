"""Build a clean, professional, presentation-ready demo dataset in one shot.

This command wipes **all** data (including any leftover rows such as the
minimal "Product A/B/C" skeleton) and then seeds the realistic FMCG
distribution demo defined in :mod:`seed_demo`.

Usage:
    python manage.py seed_demo_pro
"""

from __future__ import annotations

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.core.management.commands.reset_clean import Command as CleanCommand


class Command(BaseCommand):
    help = "Wipe everything, then seed the full professional demo dataset."

    def handle(self, *args, **options):
        self.stdout.write("Wiping ALL existing data ...")
        CleanCommand()._wipe()

        self.stdout.write("Seeding professional demo dataset ...")
        call_command("seed_demo", force=True)

        self.stdout.write(self.style.SUCCESS("Professional demo dataset is ready."))
