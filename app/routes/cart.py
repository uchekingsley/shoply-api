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
    if not isinstance(guest_items, list):
        return jsonify({"error": "items must be a list."}), 400

    warnings: list[str] = []

    for entry in guest_items:
        if not isinstance(entry, dict):
            continue
        product_id = entry.get("productId")
        variation_id = entry.get("variationId")
        try:
            qty = int(entry.get("quantity") or 1)
        except (TypeError, ValueError):
            continue

        if not product_id or qty <= 0:
            continue

        product = db.session.get(Product, product_id)
        if not product:
            warnings.append(f"Removed unavailable product ({product_id}).")
            continue

        variation = None
        if variation_id:
            variation = ProductVariation.query.filter_by(
                id=variation_id, product_id=product.id
            ).first()
            if not variation:
                warnings.append(f'Skipped unknown variation for "{product.name}".')
                continue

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


@cart_bp.patch("/<item_id>")
@jwt_required()
def update_cart_item(item_id: str):
    """Update quantity of a persisted cart item (or delete if <= 0)."""
    user_id = get_jwt_identity()
    item = CartItemModel.query.filter_by(id=item_id, user_id=user_id).first()
    if not item:
        return jsonify({"error": "Cart item not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        qty = int(data.get("quantity"))
    except (TypeError, ValueError):
        return jsonify({"error": "quantity must be a valid integer."}), 400

    if qty <= 0:
        db.session.delete(item)
        db.session.commit()
        return jsonify({"deleted": True, "id": item_id}), 200

    max_stock = item.variation.stock if item.variation else 99
    item.quantity = min(qty, max_stock)
    db.session.commit()
    return jsonify({"item": _serialize_cart_item(item)}), 200


@cart_bp.delete("/<item_id>")
@jwt_required()
def delete_cart_item(item_id: str):
    """Remove a single item from the persisted cart."""
    user_id = get_jwt_identity()
    item = CartItemModel.query.filter_by(id=item_id, user_id=user_id).first()
    if not item:
        return jsonify({"error": "Cart item not found."}), 404

    db.session.delete(item)
    db.session.commit()
    return jsonify({"deleted": True, "id": item_id}), 200


@cart_bp.post("/validate-promo")
def validate_promo():
    """Validate a promo code and return the discount amount in Naira."""
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip().upper()
    subtotal = float(data.get("subtotal") or 0)

    if not code:
        return jsonify({"valid": False, "message": "Please enter a promo code."}), 400

    if code == "SHOPLY10":
        discount = round(subtotal * 0.10, 2)
        return jsonify({
            "valid": True,
            "code": code,
            "discountAmount": discount,
            "message": "10% discount applied!",
        }), 200

    if code == "NAIJA5000":
        if subtotal < 50000:
            return jsonify({
                "valid": False,
                "code": code,
                "discountAmount": 0,
                "message": "NAIJA5000 requires a minimum subtotal of ₦50,000.",
            }), 400
        return jsonify({
            "valid": True,
            "code": code,
            "discountAmount": 5000,
            "message": "₦5,000 discount applied!",
        }), 200

    if code == "FREESHIP":
        return jsonify({
            "valid": True,
            "code": code,
            "discountAmount": 2500,
            "message": "Free shipping (₦2,500 off) applied!",
        }), 200

    return jsonify({
        "valid": False,
        "code": code,
        "discountAmount": 0,
        "message": "Invalid or expired promo code.",
    }), 400
