from flask import Blueprint, jsonify
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models import Product, WishlistItem

wishlist_bp = Blueprint("wishlist", __name__)


@wishlist_bp.get("")
@jwt_required()
def get_wishlist():
    """Return all saved products for the authenticated user."""
    user_id = get_jwt_identity()
    rows = (
        WishlistItem.query.filter_by(user_id=user_id)
        .order_by(WishlistItem.created_at.desc())
        .all()
    )
    return jsonify({"products": [r.product.to_dict() for r in rows if r.product]}), 200


@wishlist_bp.post("/<product_id>")
@jwt_required()
def add_to_wishlist(product_id: str):
    """Save a product to the user's wishlist."""
    user_id = get_jwt_identity()
    product = db.session.get(Product, product_id)
    if not product:
        return jsonify({"error": "Product not found."}), 404

    row_id = f"{user_id}_{product_id}"
    if not db.session.get(WishlistItem, row_id):
        db.session.add(WishlistItem(id=row_id, user_id=user_id, product_id=product_id))
        db.session.commit()

    return jsonify({"saved": True, "productId": product_id}), 201


@wishlist_bp.delete("/<product_id>")
@jwt_required()
def remove_from_wishlist(product_id: str):
    """Remove a product from the user's wishlist."""
    user_id = get_jwt_identity()
    row_id = f"{user_id}_{product_id}"
    row = db.session.get(WishlistItem, row_id)
    if row:
        db.session.delete(row)
        db.session.commit()

    return jsonify({"removed": True, "productId": product_id}), 200

