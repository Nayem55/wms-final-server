from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.catalog.models import Product
from apps.inventory.models import OutletStock, StockTransaction
from apps.outlets.models import Outlet


class ProductRepository:
    @staticmethod
    def get_by_barcode(barcode: str) -> Product | None:
        return Product.objects.filter(barcode=str(barcode).strip()).first()

    @staticmethod
    def get_by_barcode_or_raise(barcode: str) -> Product:
        product = ProductRepository.get_by_barcode(barcode)
        if product is None:
            raise NotFound(f"Product not found: {barcode}")
        return product


class OutletRepository:
    @staticmethod
    def get_by_name(name: str) -> Outlet | None:
        return Outlet.objects.filter(name=str(name).strip()).first()

    @staticmethod
    def get_by_name_or_raise(name: str) -> Outlet:
        outlet = OutletRepository.get_by_name(name)
        if outlet is None:
            raise NotFound(f"Outlet not found: {name}")
        return outlet


class OutletStockRepository:
    @staticmethod
    def get_row(product: Product, outlet: Outlet) -> OutletStock | None:
        return OutletStock.objects.filter(product=product, outlet=outlet).first()

    @staticmethod
    def get_or_create_row(product: Product, outlet: Outlet) -> OutletStock:
        row, _ = OutletStock.objects.get_or_create(product=product, outlet=outlet)
        return row
