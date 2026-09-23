from django.contrib import admin

from apps.targets.models import BrandTarget, CategoryTarget, UserTarget

admin.site.register(UserTarget)
admin.site.register(CategoryTarget)
admin.site.register(BrandTarget)
