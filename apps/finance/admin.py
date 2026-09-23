from django.contrib import admin

from apps.finance.models import MoneyTransaction

admin.site.register(MoneyTransaction)
