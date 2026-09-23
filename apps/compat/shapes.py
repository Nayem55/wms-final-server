"""Shape Django models like the old Node/Mongo API for Uni-frontend."""

from __future__ import annotations


def node_user(user) -> dict:
    if user is None:
        return None
    return {
        "_id": str(user.pk),
        "id": user.pk,
        "number": user.phone_number,
        "phone_number": user.phone_number,
        "name": user.first_name or user.username,
        "username": user.username,
        "email": user.email or "",
        "role": user.role,
        "outlet": user.outlet or "",
        "zone": user.zone or "",
        "group": user.group or "",
        "asm": user.asm or "",
        "rsm": user.rsm or "",
        "som": user.som or "",
        "avatar": user.avatar or "",
        "avatarUrl": user.avatar or "",
        "attendance_id": None,
    }


def node_outlet(outlet) -> dict:
    return {
        "_id": str(outlet.pk),
        "id": outlet.pk,
        "outlet_name": outlet.name,
        "name": outlet.name,
        "proprietor_name": outlet.proprietor_name,
        "proprietorName": outlet.proprietor_name,
        "address": outlet.address,
        "contact_number": outlet.contact_number,
        "contactNumber": outlet.contact_number,
        "nid_number": outlet.nid_number,
        "nidNumber": outlet.nid_number,
        "bin_number": outlet.bin_number,
        "tin_number": outlet.tin_number,
        "attachment": outlet.attachment,
        "current_due": float(outlet.current_due),
        "opening_due": float(outlet.opening_due),
        "created_at": outlet.created_at,
        "updated_at": outlet.updated_at,
    }


def node_product(product) -> dict:
    price_list = {}
    for price in product.prices.all():
        key = price.outlet_name or (price.price_level.name if price.price_level_id else "default")
        price_list[key] = {
            "dp": float(price.dp),
            "tp": float(price.tp),
            "mrp": float(price.mrp),
        }
    return {
        "_id": str(product.pk),
        "id": product.pk,
        "barcode": product.barcode,
        "name": product.name,
        "category": product.category.name if product.category_id else "",
        "brand": product.brand.name if product.brand_id else "",
        "category_id": product.category_id,
        "brand_id": product.brand_id,
        "dp": float(product.dp),
        "tp": float(product.tp),
        "mrp": float(product.mrp),
        "promoDP": float(product.promo_dp) if product.promo_dp is not None else None,
        "promoTP": float(product.promo_tp) if product.promo_tp is not None else None,
        "promo_dp": float(product.promo_dp) if product.promo_dp is not None else None,
        "promo_tp": float(product.promo_tp) if product.promo_tp is not None else None,
        "priceList": price_list,
    }


def node_stock_block(row) -> dict:
    return {
        "openingStock": float(row.opening_stock),
        "currentStock": float(row.current_stock),
        "openingStockValueDP": float(row.opening_stock_value_dp),
        "openingStockValueTP": float(row.opening_stock_value_tp),
        "currentStockValueDP": float(row.current_stock_value_dp),
        "currentStockValueTP": float(row.current_stock_value_tp),
    }


def node_category(obj) -> dict:
    return {"_id": str(obj.pk), "id": obj.pk, "name": obj.name}


def node_brand(obj) -> dict:
    return {"_id": str(obj.pk), "id": obj.pk, "name": obj.name}


def node_pricelevel(obj) -> dict:
    return {
        "_id": str(obj.pk),
        "id": obj.pk,
        "name": obj.name,
        "displayName": obj.display_name or obj.name,
        "display_name": obj.display_name or obj.name,
    }
