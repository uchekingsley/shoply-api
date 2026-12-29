from datetime import datetime, timedelta, timezone
import uuid
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models import (
    AuditLog,
    CartItemModel,
    DeliveryAddress,
    DeliveryAssignment,
    Order,
    OrderItem,
    Product,
    ProductVariation,
    PromoCode,
    RiderProfile,
    User,
)
from app.features.notifications.routes import create_user_notification
from app.services.supabase_storage import create_signed_upload_url

orders_bp = Blueprint("orders", __name__)

VALID_PROMO_CODES = {
    "SHOPLY10": 10,
    "NAIJA10": 10,
    "WELCOME": 10,
}

PAYMENT_LABELS = {
    "card": "Paystack Card / USSD",
    "transfer": "Instant Bank Transfer",
    "cod": "Cash on Delivery",
}


def calculate_nigeria_delivery_fee(state: str) -> int:
    s = state.lower()
    if "lagos" in s:
        return 2500
    if "abuja" in s:
        return 3500
    return 4500


def expire_stale_pending_orders(minutes: int = 30) -> int:
    """Cancel unpaid non-COD orders older than `minutes` and restore variation stock safely."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    stale_ids = [
        row.id
        for row in Order.query.filter(
            Order.payment_method != "cod",
            Order.payment_status == "pending",
            Order.status == "Processing",
            Order.created_at < cutoff,
        ).all()
    ]
    if not stale_ids:
        return 0

    expired_count = 0
    for oid in stale_ids:
        order = (
            db.session.query(Order)
            .filter_by(id=oid)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if (
            not order
            or order.payment_method == "cod"
            or order.payment_status != "pending"
            or order.status != "Processing"
        ):
            db.session.rollback()
            continue
        order.status = "Cancelled"
        order.payment_status = "failed"
        for item in order.items:
            if item.variation_name:
                variation = (
                    db.session.query(ProductVariation)
                    .filter_by(product_id=item.product_id, name=item.variation_name)
                    .populate_existing()
                    .with_for_update()
                    .first()
                )
                if variation:
                    variation.stock += item.quantity
                    variation.is_available = True
        db.session.commit()
        expired_count += 1

    return expired_count


@orders_bp.get("")
@jwt_required()
def list_orders():
    """List all orders for the authenticated user, newest first (paginated)."""
    expire_stale_pending_orders()
    user_id = get_jwt_identity()
    page = max(1, request.args.get("page", default=1, type=int))
    limit = min(50, max(1, request.args.get("limit", default=20, type=int)))
    paginated = (
        Order.query.filter_by(user_id=user_id)
        .order_by(Order.created_at.desc())
        .paginate(page=page, per_page=limit, error_out=False)
    )
    return jsonify({
        "orders": [o.to_dict() for o in paginated.items],
        "pagination": {
            "page": page,
            "limit": limit,
            "total": paginated.total,
            "pages": paginated.pages,
        },
    }), 200


@orders_bp.get("/<order_id>")
@jwt_required()
def get_order(order_id: str):
    """Fetch a single order owned by the authenticated user."""
    user_id = get_jwt_identity()
    order = Order.query.filter_by(id=order_id, user_id=user_id).first()
    if not order:
        return jsonify({"error": "Order not found."}), 404

    return jsonify({"order": order.to_dict()}), 200


@orders_bp.get("/<order_id>/tracking")
@jwt_required()
def get_order_tracking(order_id: str):
    """Return assigned rider live location, vehicle info, and active delivery PIN for the order owner."""
    user_id = get_jwt_identity()
    order = Order.query.filter_by(id=order_id, user_id=user_id).first()
    if not order:
        return jsonify({"error": "Order not found."}), 404

    assignment = (
        DeliveryAssignment.query.filter(
            DeliveryAssignment.order_id == order.id,
            DeliveryAssignment.status != "rejected",
        )
        .order_by(DeliveryAssignment.assigned_at.desc())
        .first()
    )

    if not assignment:
        return jsonify({
            "orderId": order.id,
            "orderStatus": order.status,
            "timelineStep": order.timeline_step,
            "delivery": None,
            "rider": None,
        }), 200

    rider_user = db.session.get(User, assignment.rider_id)
    rider_profile = RiderProfile.query.filter_by(user_id=assignment.rider_id).first()
    show_pin = assignment.status in ("assigned", "accepted", "picked_up", "in_transit")

    # Privacy-safe multi-stop count: expose ONLY how many stops are ahead (no other customer info)
    stops_ahead = 0
    active_stops_count = 0
    if show_pin:
        active_for_rider = (
            DeliveryAssignment.query.filter(
                DeliveryAssignment.rider_id == assignment.rider_id,
                DeliveryAssignment.status.in_(("assigned", "accepted", "picked_up", "in_transit")),
            )
            .all()
        )
        priority = {"in_transit": 0, "picked_up": 1, "accepted": 2, "assigned": 3}
        active_for_rider.sort(key=lambda d: (priority.get(d.status, 9), d.assigned_at))
        active_stops_count = len(active_for_rider)
        for idx, d in enumerate(active_for_rider):
            if d.id == assignment.id:
                stops_ahead = idx
                break

    return jsonify({
        "orderId": order.id,
        "orderStatus": order.status,
        "timelineStep": order.timeline_step,
        "delivery": {
            "id": assignment.id,
            "status": assignment.status,
            "deliveryPin": assignment.delivery_pin if show_pin else None,
            "stopsAhead": stops_ahead,
            "activeStopsCount": active_stops_count,
            "assignedAt": assignment.assigned_at.isoformat(),
            "deliveredAt": (
                assignment.delivered_at.isoformat() if assignment.delivered_at else None
            ),
        },
        "rider": {
            "fullName": rider_user.full_name if rider_user else "Shoply Rider",
            "phoneNumber": rider_user.phone_number if rider_user else None,
            "vehicleType": rider_profile.vehicle_type if rider_profile else "motorcycle",
            "plateNumber": rider_profile.plate_number if rider_profile else None,
            "currentLat": rider_profile.current_lat if rider_profile else None,
            "currentLng": rider_profile.current_lng if rider_profile else None,
            "lastLocationAt": (
                rider_profile.last_location_at.isoformat()
                if rider_profile and rider_profile.last_location_at
                else None
            ),
        },
    }), 200


@orders_bp.post("")
@jwt_required()
def create_order():
    """
    Transactional Checkout (PRD Section 11.4 & Rule 11):
    - Revalidates prices, promo codes, delivery fee, and stock on the server.
    - Atomically deducts variation stock and saves the order.
    """
    user_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}

    raw_items = data.get("items") or []
    address_id = (data.get("addressId") or "").strip()
    payment_method = (data.get("paymentMethod") or "card").strip()
    promo_code = (data.get("promoCode") or "").strip().upper() or None

    if not isinstance(raw_items, list) or not raw_items:
        return jsonify({"error": "Your cart is empty."}), 400

    if payment_method == "cod":
        return jsonify({
            "error": "Pay on Delivery is currently unavailable. Please pay securely with Paystack Card or Bank Transfer."
        }), 400

    if payment_method not in PAYMENT_LABELS:
        return jsonify({"error": "Invalid payment method."}), 400

    address = DeliveryAddress.query.filter_by(id=address_id, user_id=user_id).first()
    if not address:
        return jsonify({"error": "Valid delivery address is required."}), 400

    subtotal = 0
    order_items: list[OrderItem] = []

    for entry in raw_items:
        if not isinstance(entry, dict):
            return jsonify({"error": "Invalid cart item format."}), 400

        product_id = entry.get("productId")
        variation_id = entry.get("variationId")
        try:
            qty = int(entry.get("quantity"))
        except (TypeError, ValueError):
            return jsonify({"error": "Item quantity must be a valid integer."}), 400

        if not product_id or qty <= 0:
            return jsonify({"error": "Invalid item quantity."}), 400

        product = db.session.get(Product, product_id)
        if not product:
            return jsonify({"error": f"Product {product_id} is no longer available."}), 404

        if product.variations and not variation_id:
            return jsonify({"error": f'Please select a variation for "{product.name}".'}), 400

        variation = None
        if variation_id:
            variation = (
                ProductVariation.query.filter_by(id=variation_id, product_id=product.id)
                .with_for_update()
                .first()
            )
            if not variation or not variation.is_available:
                return jsonify({"error": f'Selected option for "{product.name}" is unavailable.'}), 409
            if variation.stock < qty:
                return jsonify({
                    "error": f'Only {variation.stock} unit(s) left for "{product.name}" ({variation.name}).'
                }), 409
            # Atomic stock deduction
            variation.stock -= qty
            if variation.stock == 0:
                variation.is_available = False
            unit_price = variation.price
        else:
            unit_price = product.price

        line_subtotal = unit_price * qty
        subtotal += line_subtotal

        order_items.append(
            OrderItem(
                product_id=product.id,
                product_name=product.name,
                variation_name=variation.name if variation else None,
                quantity=qty,
                unit_price=unit_price,
                subtotal=line_subtotal,
                image=product.images[0] if product.images else None,
            )
        )

    discount = 0
    if promo_code:
        promo = db.session.get(PromoCode, promo_code.upper())
        if promo:
            valid, promo_discount, _ = promo.compute_discount(subtotal)
            if valid:
                discount = int(promo_discount)
                promo.uses_count += 1
        elif promo_code in VALID_PROMO_CODES:
            discount = int((subtotal * VALID_PROMO_CODES[promo_code]) / 100)
    delivery_fee = calculate_nigeria_delivery_fee(address.state)
    total = max(0, subtotal - discount + delivery_fee)

    order_id = f"SHP-{uuid.uuid4().hex[:8].upper()}"
    while db.session.get(Order, order_id):
        order_id = f"SHP-{uuid.uuid4().hex[:8].upper()}"

    order = Order(
        id=order_id,
        user_id=user_id,
        status="Processing",
        timeline_step=1,
        payment_method=payment_method,
        payment_label=PAYMENT_LABELS[payment_method],
        payment_status="cod" if payment_method == "cod" else "pending",
        delivery_address_snapshot=address.to_dict(),
        subtotal=subtotal,
        discount=discount,
        delivery_fee=delivery_fee,
        total=total,
        promo_code=promo_code if discount > 0 else None,
        items=order_items,
    )

    db.session.add(order)
    # Clear persisted DB cart for this user upon successful order
    CartItemModel.query.filter_by(user_id=user_id).delete()
    db.session.commit()

    return jsonify({"order": order.to_dict()}), 201



@orders_bp.patch("/<order_id>/cancel")
@jwt_required()
def cancel_order(order_id: str):
    """Cancel a Processing order, restore reserved variation stock, and flag paid orders for refund."""
    user_id = get_jwt_identity()
    order = (
        db.session.query(Order)
        .filter_by(id=order_id, user_id=user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not order:
        return jsonify({"error": "Order not found."}), 404

    if order.status != "Processing":
        return jsonify({"error": "Only Processing orders can be cancelled."}), 400

    for item in order.items:
        if item.variation_name:
            variation = (
                ProductVariation.query.filter_by(
                    product_id=item.product_id, name=item.variation_name
                )
                .with_for_update()
                .first()
            )
            if variation:
                variation.stock += item.quantity
                variation.is_available = variation.stock > 0

    order.status = "Cancelled"
    if order.payment_status == "paid":
        order.payment_status = "needs_refund"
        db.session.add(
            AuditLog(
                id=f"aud-{uuid.uuid4().hex[:10]}",
                admin_id=f"user:{user_id}",
                action="order.cancelled_paid_needs_refund",
                target_type="order",
                target_id=order.id,
                details={
                    "reference": order.payment_reference,
                    "amount": order.total,
                },
            )
        )
    db.session.commit()
    return jsonify({"order": order.to_dict()}), 200


@orders_bp.post("/<order_id>/return/upload-url")
@jwt_required()
def get_return_photo_upload_url(order_id: str):
    """Issue a short-lived signed upload URL for customer return evidence photos."""
    user_id = get_jwt_identity()
    order = Order.query.filter_by(id=order_id, user_id=user_id).first()
    if not order:
        return jsonify({"error": "Order not found."}), 404
    if order.status != "Delivered":
        return jsonify({"error": "Only Delivered orders are eligible for return photos."}), 400

    data = request.get_json(silent=True) or {}
    content_type = (data.get("contentType") or "image/jpeg").strip().lower()
    try:
        signed = create_signed_upload_url(
            purpose="return",
            owner_id=f"returns/{user_id}",
            doc_type=order.id,
            content_type=content_type,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503

    return jsonify(signed), 200


@orders_bp.post("/<order_id>/return")
@jwt_required()
def request_order_return(order_id: str):
    """Allow a customer to request a return/refund on a Delivered order with reason, note, and photo evidence."""
    user_id = get_jwt_identity()
    order = Order.query.filter_by(id=order_id, user_id=user_id).first()
    if not order:
        return jsonify({"error": "Order not found."}), 404

    if order.status != "Delivered":
        return jsonify({"error": "Only Delivered orders are eligible for a return request."}), 400

    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "Other").strip()[:64]
    note = (data.get("note") or "").strip()[:1000] or None
    raw_photos = data.get("photoPaths") or []
    if not isinstance(raw_photos, list):
        return jsonify({"error": "photoPaths must be a list of uploaded photo paths."}), 400
    if len(raw_photos) > 3:
        return jsonify({"error": "You can attach up to 3 photos."}), 400

    expected_prefix = f"returns/{user_id}/"
    cleaned_photos = []
    for p in raw_photos:
        path = str(p or "").strip().lstrip("/")
        if not path or not path.startswith(expected_prefix) or ".." in path:
            return jsonify({"error": "Invalid return photo path."}), 400
        cleaned_photos.append(path)

    order.status = "Return Requested"
    order.return_reason = reason
    order.return_note = note
    order.return_photos = cleaned_photos
    order.return_requested_at = datetime.now(timezone.utc)
    create_user_notification(
        user_id=user_id,
        title=f"Return Requested for {order.id}",
        message=f"We received your return request ({reason}). Our team will review it shortly.",
        category="order",
    )
    db.session.commit()
    return jsonify({"order": order.to_dict()}), 200
