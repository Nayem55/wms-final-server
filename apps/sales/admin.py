from django.contrib import admin

from apps.sales.models import Sale, SaleLine

admin.site.register(Sale)
admin.site.register(SaleLine)
