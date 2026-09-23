
from django.contrib import admin
from apps.inventory.models import OutletStock, OrderRequest, OrderRequestItem, StockTransaction
admin.site.register(OutletStock)
admin.site.register(StockTransaction)
admin.site.register(OrderRequest)
admin.site.register(OrderRequestItem)
