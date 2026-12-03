from functools import wraps
import uuid
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models import Order, Product, ProductVariation, PromoCode, User
from app.routes.orders import expire_stale_pending_orders

admin_bp = Blueprint("admin", __name__)

STATUS_TO_STEP = {
    "Processing": 1,
    "Shipped": 2,
    "In Transit": 3,
    "Delivered": 4,
    "Cancelled": 1,
}


def admin_required(fn):
    """Ensure the authenticated user has role == 'admin'."""

    @wraps(fn)
    @jwt_required()
    def wrapper(*args, **kwargs):
        user_id = get_jwt_identity()
        user = db.session.get(User, user_id)
        if not user or user.role != "admin":
            return jsonify({"error": "Admin access required."}), 403
        return fn(*args, **kwargs)

    return wrapper


@admin_bp.get("/orders")
@admin_required
def admin_list_orders():
    """List all customer orders (newest first)."""
    expire_stale_pending_orders()
    orders = Order.query.order_by(Order.created_at.desc()).limit(100).all()
    return jsonify({"orders": [o.to_dict() for o in orders]}), 200


@admin_bp.patch("/orders/<order_id>/status")
@admin_required
def admin_update_order_status(order_id: str):
    """Advance or update an order's fulfillment status."""
    order = db.session.get(Order, order_id)
    if not order:
        return jsonify({"error": "Order not found."}), 404

    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    if new_status not in STATUS_TO_STEP:
        return jsonify({
            "error": f"Invalid status. Choose from: {', '.join(STATUS_TO_STEP.keys())}"
        }), 400

    order.status = new_status
    order.timeline_step = STATUS_TO_STEP[new_status]
    db.session.commit()
    return jsonify({"order": order.to_dict()}), 200


@admin_bp.post("/orders/expire-stale")
@admin_required
def admin_expire_stale_orders():
    """Manually trigger expiration of unpaid orders older than 30 minutes."""
    count = expire_stale_pending_orders(minutes=30)
    return jsonify({"expiredCount": count}), 200


@admin_bp.post("/products")
@admin_required
def admin_create_product():
    """Create a new catalog product."""
    data = request.get_json(silent=True) or {}
    required = ["name", "categoryId", "price"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    pid = data.get("id") or f"prod-{uuid.uuid4().hex[:8]}"
    product = Product(
        id=pid,
        name=data["name"].strip(),
        slug=(data.get("slug") or data["name"].strip().lower().replace(" ", "-")),
        category_id=data["categoryId"],
        price=int(data["price"]),
        original_price=int(data["originalPrice"]) if data.get("originalPrice") else None,
        description=(data.get("description") or "").strip(),
        images=data.get("images") or [],
        brand=(data.get("brand") or "").strip() or None,
    )
    db.session.add(product)
    db.session.commit()
    return jsonify({"product": product.to_dict()}), 201


@admin_bp.patch("/products/<product_id>/stock")
@admin_required
def admin_update_stock(product_id: str):
    """Update stock for a product variation."""
    data = request.get_json(silent=True) or {}
    variation_id = (data.get("variationId") or "").strip()
    stock = data.get("stock")
    if not variation_id or stock is None or int(stock) < 0:
        return jsonify({"error": "variationId and non-negative stock are required."}), 400

    variation = ProductVariation.query.filter_by(
        id=variation_id, product_id=product_id
    ).first()
    if not variation:
        return jsonify({"error": "Variation not found."}), 404

    variation.stock = int(stock)
    variation.is_available = variation.stock > 0
    db.session.commit()
    return jsonify({"variationId": variation.id, "stock": variation.stock}), 200


@admin_bp.get("/promos")
@admin_required
def admin_list_promos():
    """List all promo codes."""
    promos = PromoCode.query.all()
    return jsonify({"promos": [p.to_dict() for p in promos]}), 200


@admin_bp.post("/promos")
@admin_required
def admin_create_promo():
    """Create or update a promo code in the promo_codes table."""
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip().upper()
    discount_type = (data.get("discountType") or "percent").strip()
    discount_value = int(data.get("discountValue") or 0)
    min_subtotal = int(data.get("minSubtotal") or 0)
    max_uses = int(data["maxUses"]) if data.get("maxUses") is not None else None

    if not code or discount_type not in ("percent", "fixed") or discount_value <= 0:
        return jsonify({"error": "Valid code, discountType, and discountValue are required."}), 400

    promo = db.session.get(PromoCode, code)
    if not promo:
        promo = PromoCode(code=code)
        db.session.add(promo)

    promo.discount_type = discount_type
    promo.discount_value = discount_value
    promo.min_subtotal = min_subtotal
    promo.max_uses = max_uses
    promo.is_active = bool(data.get("isActive", True))
    db.session.commit()
    return jsonify({"promo": promo.to_dict()}), 201
