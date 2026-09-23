
from django.contrib import admin
from apps.catalog.models import Brand, Category, PriceLevel, Product, ProductPrice

admin.site.register(Category)
admin.site.register(Brand)
admin.site.register(PriceLevel)
admin.site.register(Product)
admin.site.register(ProductPrice)
