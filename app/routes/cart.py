from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models import CartItemModel, Product, ProductVariation

cart_bp = Blueprint("cart", __name__)


def _serialize_cart_item(item: CartItemModel) -> dict:
    unit_price = item.variation.price if item.variation else item.product.price
    return {
        "id": item.id,
        "productId": item.product_id,
        "variationId": item.variation_id,
        "product": item.product.to_dict(),
        "selectedVariation": item.variation.to_dict() if item.variation else None,
        "quantity": item.quantity,
        "unitPrice": unit_price,
        "subtotal": unit_price * item.quantity,
    }


@cart_bp.get("")
@jwt_required()
def get_cart():
    """Return the authenticated user's persisted cart with live prices."""
    user_id = get_jwt_identity()
    items = CartItemModel.query.filter_by(user_id=user_id).all()
    return jsonify({"items": [_serialize_cart_item(i) for i in items]}), 200


@cart_bp.post("/merge")
@jwt_required()
def merge_guest_cart():
    """Merge local guest cart items into DB cart on login (PRD Rule 13)."""
    user_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    guest_items = data.get("items") or []
    warnings: list[str] = []

    for entry in guest_items:
        product_id = entry.get("productId")
        variation_id = entry.get("variationId")
        qty = int(entry.get("quantity") or 1)
        if not product_id or qty <= 0:
            continue

        product = db.session.get(Product, product_id)
        if not product:
            warnings.append(f"Removed unavailable product ({product_id}).")
            continue

        variation = db.session.get(ProductVariation, variation_id) if variation_id else None
        max_stock = variation.stock if variation else 99
        if max_stock <= 0 or (variation and not variation.is_available):
            warnings.append(f'"{product.name}" is out of stock and was skipped.')
            continue

        line_id = f"{user_id}_{product_id}_{variation_id or 'base'}"
        existing = db.session.get(CartItemModel, line_id)

        if existing:
            new_qty = min(existing.quantity + qty, max_stock)
            if new_qty < existing.quantity + qty:
                warnings.append(f'Adjusted "{product.name}" quantity to available stock ({max_stock}).')
            existing.quantity = new_qty
        else:
            capped_qty = min(qty, max_stock)
            if capped_qty < qty:
                warnings.append(f'Adjusted "{product.name}" quantity to available stock ({max_stock}).')
            db.session.add(
                CartItemModel(
                    id=line_id,
                    user_id=user_id,
                    product_id=product_id,
                    variation_id=variation_id,
                    quantity=capped_qty,
                )
            )

    db.session.commit()
    merged = CartItemModel.query.filter_by(user_id=user_id).all()
    return jsonify({
        "items": [_serialize_cart_item(i) for i in merged],
        "warnings": warnings,
    }), 200

