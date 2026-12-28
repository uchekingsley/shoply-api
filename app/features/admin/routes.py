from datetime import datetime, timedelta, timezone
from functools import wraps
import logging
import os
import secrets
import uuid
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

logger = logging.getLogger(__name__)

from app.extensions import db
from app.features.auth.routes import EMAIL_REGEX
from app.models import (
    AuditLog,
    Banner,
    Category,
    DeliveryAssignment,
    Order,
    Product,
    ProductVariation,
    PromoCode,
    RiderBankAccount,
    RiderPayout,
    RiderProfile,
    RiderTransaction,
    User,
)
from app.features.notifications.routes import create_user_notification
from app.features.orders.routes import expire_stale_pending_orders
from app.features.rider.routes import compute_rider_ledger
from app.services.notifications_sender import send_expo_push
from app.services.paystack_transfers import (
    PaystackRejected,
    initiate_transfer,
    verify_transaction,
    verify_transfer,
)
from app.services.supabase_storage import create_signed_read_url

admin_bp = Blueprint("admin", __name__)

STATUS_TO_STEP = {
    "Processing": 1,
    "Shipped": 2,
    "In Transit": 3,
    "Delivered": 4,
    "Return Requested": 4,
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


def _log_admin_action(
    action: str,
    target_type: str,
    target_id: str | None = None,
    details: dict | None = None,
) -> None:
    """Record a sensitive admin action in the audit_logs table."""
    admin_id = get_jwt_identity()
    admin_user = db.session.get(User, admin_id) if admin_id else None
    db.session.add(
        AuditLog(
            id=f"aud-{uuid.uuid4().hex[:10]}",
            admin_id=admin_id or "unknown",
            admin_email=admin_user.email if admin_user else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    )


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
    create_user_notification(
        user_id=order.user_id,
        title=f"Order {order.id} {new_status}",
        message=f"Your order {order.id} status is now {new_status}.",
        category="order",
    )
    _log_admin_action("order.status_updated", "order", order.id, {"status": new_status})
    db.session.commit()
    return jsonify({"order": order.to_dict()}), 200


@admin_bp.post("/orders/expire-stale")
@admin_required
def admin_expire_stale_orders():
    """Manually trigger expiration of unpaid orders older than 30 minutes."""
    count = expire_stale_pending_orders(minutes=30)
    return jsonify({"expiredCount": count}), 200


@admin_bp.get("/orders/<order_id>/return-photos")
@admin_required
def admin_get_order_return_photos(order_id: str):
    """Return signed read URLs for customer return evidence photos."""
    order = db.session.get(Order, order_id)
    if not order:
        return jsonify({"error": "Order not found."}), 404
    photos = list(order.return_photos or [])
    urls = []
    for path in photos:
        signed = create_signed_read_url("delivery-pod", path)
        if signed:
            urls.append(signed)
    return jsonify({"orderId": order.id, "photoUrls": urls}), 200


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
    brand = (data.get("brand") or "").strip()
    specs = dict(data.get("specifications") or {})
    if brand:
        specs.setdefault("Brand", brand)

    product = Product(
        id=pid,
        name=data["name"].strip(),
        slug=(data.get("slug") or data["name"].strip().lower().replace(" ", "-")),
        category_id=data["categoryId"],
        price=int(data["price"]),
        original_price=int(data["originalPrice"]) if data.get("originalPrice") else None,
        description=(data.get("description") or "").strip(),
        images=data.get("images") or [],
        specifications=specs or None,
    )
    db.session.add(product)
    _log_admin_action("product.created", "product", pid, {"name": product.name, "price": product.price})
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


@admin_bp.patch("/products/<product_id>")
@admin_required
def admin_update_product(product_id: str):
    """Update product fields."""
    product = db.session.get(Product, product_id)
    if not product:
        return jsonify({"error": "Product not found."}), 404

    data = request.get_json(silent=True) or {}
    if "name" in data:
        product.name = data["name"].strip()
    if "price" in data:
        product.price = int(data["price"])
    if "originalPrice" in data:
        product.original_price = int(data["originalPrice"]) if data["originalPrice"] else None
    if "description" in data:
        product.description = data["description"].strip()
    if "images" in data:
        product.images = data["images"]
    if "brand" in data and data["brand"]:
        specs = dict(product.specifications or {})
        specs["Brand"] = str(data["brand"]).strip()
        product.specifications = specs
    db.session.commit()
    return jsonify({"product": product.to_dict()}), 200


@admin_bp.delete("/products/<product_id>")
@admin_required
def admin_delete_product(product_id: str):
    """Delete a product from the catalog."""
    product = db.session.get(Product, product_id)
    if not product:
        return jsonify({"error": "Product not found."}), 404
    db.session.delete(product)
    _log_admin_action("product.deleted", "product", product_id)
    db.session.commit()
    return jsonify({"deleted": True, "id": product_id}), 200


@admin_bp.get("/categories")
@admin_required
def admin_list_categories():
    """List all categories."""
    cats = Category.query.all()
    return jsonify({"categories": [c.to_dict() for c in cats]}), 200


@admin_bp.post("/categories")
@admin_required
def admin_create_category():
    """Create a new product category."""
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Category name is required."}), 400
    cid = data.get("id") or f"cat-{uuid.uuid4().hex[:6]}"
    slug = (data.get("slug") or name.lower().replace(" ", "-")).strip()
    cat = Category(
        id=cid,
        name=name,
        slug=slug,
        icon_name=data.get("iconName"),
        image=data.get("image"),
    )
    db.session.add(cat)
    db.session.commit()
    return jsonify({"category": cat.to_dict()}), 201


@admin_bp.get("/customers")
@admin_required
def admin_list_customers():
    """List registered customers."""
    users = User.query.order_by(User.created_at.desc()).limit(100).all()
    return jsonify({"customers": [u.to_dict() for u in users]}), 200


@admin_bp.get("/analytics")
@admin_required
def admin_analytics():
    """Return revenue, order counts, and low-stock summary for the admin dashboard."""
    orders = Order.query.all()
    total_revenue = sum(o.total for o in orders if o.payment_status == "paid")
    by_status = {}
    for o in orders:
        by_status[o.status] = by_status.get(o.status, 0) + 1
    low_stock = ProductVariation.query.filter(ProductVariation.stock <= 5).all()
    return jsonify({
        "totalRevenue": total_revenue,
        "totalOrders": len(orders),
        "ordersByStatus": by_status,
        "lowStockCount": len(low_stock),
    }), 200


ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


@admin_bp.post("/uploads/presign")
@admin_required
def admin_presign_upload():
    """Generate an S3 presigned PUT URL for product/asset uploads."""
    data = request.get_json(silent=True) or {}
    raw_name = os.path.basename((data.get("filename") or f"{uuid.uuid4().hex}.jpg").strip())
    filename = raw_name.replace(" ", "-") or f"{uuid.uuid4().hex}.jpg"
    content_type = (data.get("contentType") or "image/jpeg").strip().lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        return jsonify({
            "error": "Unsupported file type. Allowed: image/jpeg, image/png, image/webp."
        }), 400

    bucket = os.getenv("S3_BUCKET_NAME", "").strip()
    region = os.getenv("AWS_REGION", "us-east-1").strip()
    if not bucket:
        return jsonify({"error": "S3_BUCKET_NAME is not configured on server."}), 500

    key = f"products/{uuid.uuid4().hex}-{filename}"

    try:
        import boto3
    except ImportError:
        return jsonify({"error": "boto3 is not installed on server."}), 500

    s3 = boto3.client("s3", region_name=region)
    upload_url = s3.generate_presigned_url(
        "put_object",
        Params={"Bucket": bucket, "Key": key, "ContentType": content_type},
        ExpiresIn=300,
    )
    public_url = f"https://{bucket}.s3.{region}.amazonaws.com/{key}"
    return jsonify({"uploadUrl": upload_url, "publicUrl": public_url, "key": key}), 200


@admin_bp.get("/staff")
@admin_required
def admin_list_staff():
    """List all administrator accounts."""
    admins = User.query.filter_by(role="admin").order_by(User.created_at.desc()).all()
    return jsonify({"staff": [u.to_dict() for u in admins]}), 200


@admin_bp.post("/staff")
@admin_required
def admin_create_staff():
    """Create a new admin account directly without using the mobile app."""
    data = request.get_json(silent=True) or {}
    first_name = (data.get("firstName") or "").strip()
    last_name = (data.get("lastName") or "").strip()
    full_name = f"{first_name} {last_name}".strip() or (data.get("fullName") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not full_name or not email:
        return jsonify({"error": "First name, last name, and email are required."}), 400
    if not EMAIL_REGEX.match(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "An account with this email already exists."}), 409

    admin_user = User(
        id=f"usr-{uuid.uuid4().hex[:10]}",
        full_name=full_name,
        email=email,
        role="admin",
    )
    admin_user.set_password(password)
    db.session.add(admin_user)
    _log_admin_action("staff.created", "user", admin_user.id, {"email": email})
    db.session.commit()
    return jsonify({"admin": admin_user.to_dict()}), 201


@admin_bp.get("/audit-logs")
@admin_required
def admin_list_audit_logs():
    """Return recent sensitive admin actions (newest first)."""
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(100).all()
    return jsonify({"auditLogs": [log.to_dict() for log in logs]}), 200


@admin_bp.get("/riders")
@admin_required
def admin_list_riders():
    """List all registered riders and their verification/online status."""
    profiles = RiderProfile.query.order_by(RiderProfile.created_at.desc()).all()
    return jsonify({"riders": [p.to_dict() for p in profiles]}), 200


@admin_bp.patch("/riders/<user_id>/verification")
@admin_required
def admin_verify_rider(user_id: str):
    """Approve, reject, or suspend a rider account."""
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    data = request.get_json(silent=True) or {}
    status = (data.get("status") or "").strip().lower()
    rejection_reason = (data.get("rejectionReason") or "").strip() or None
    if status not in ("approved", "rejected", "suspended", "pending"):
        return jsonify({
            "error": "Invalid status. Choose from: approved, rejected, suspended, pending."
        }), 400
    if status in ("rejected", "suspended") and not rejection_reason:
        return jsonify({
            "error": "rejectionReason is required when rejecting or suspending a rider."
        }), 400

    profile.verification_status = status
    profile.rejection_reason = None if status == "approved" else rejection_reason
    if status != "approved":
        profile.is_online = False
    push_body = (
        f"Your rider account status is now {status}: {rejection_reason}"
        if rejection_reason
        else f"Your rider account status is now {status}."
    )
    create_user_notification(
        user_id=user_id,
        title="Shoply Rider Verification Update",
        message=push_body,
        category="system",
    )
    _log_admin_action(
        "rider.verification_updated",
        "user",
        user_id,
        {"status": status, "rejectionReason": rejection_reason},
    )
    db.session.commit()
    send_expo_push(
        profile.expo_push_token,
        title="Shoply Rider Verification Update",
        body=push_body,
        data={"type": "verification_updated", "status": status},
    )
    return jsonify({"riderProfile": profile.to_dict()}), 200


@admin_bp.get("/riders/<user_id>/documents")
@admin_required
def admin_get_rider_documents(user_id: str):
    """Return short-lived Supabase signed URLs for inspecting a rider's private KYC documents."""
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    return jsonify({
        "documents": {
            "idDocumentUrl": create_signed_read_url("rider-kyc", profile.id_document_path),
            "driversLicenseUrl": create_signed_read_url("rider-kyc", profile.drivers_license_path),
            "vehicleInsuranceUrl": create_signed_read_url("rider-kyc", profile.vehicle_insurance_path),
            "selfieUrl": create_signed_read_url("rider-kyc", profile.selfie_path),
        }
    }), 200


@admin_bp.get("/deliveries/<delivery_id>/pod")
@admin_required
def admin_get_delivery_pod(delivery_id: str):
    """Return a short-lived signed URL for viewing a delivery's Proof of Delivery photo."""
    delivery = db.session.get(DeliveryAssignment, delivery_id)
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    return jsonify({
        "podPhotoUrl": create_signed_read_url("delivery-pod", delivery.pod_photo_path),
    }), 200


@admin_bp.post("/orders/<order_id>/assign-rider")
@admin_required
def admin_assign_rider(order_id: str):
    """Assign an approved rider to an order and generate a 4-digit customer delivery PIN."""
    order = db.session.get(Order, order_id)
    if not order:
        return jsonify({"error": "Order not found."}), 404

    existing_active = DeliveryAssignment.query.filter(
        DeliveryAssignment.order_id == order.id,
        DeliveryAssignment.status.in_(["assigned", "accepted", "picked_up", "in_transit"]),
    ).first()
    if existing_active:
        return jsonify({
            "error": "Order already has an active rider assignment.",
            "activeDeliveryId": existing_active.id,
        }), 409

    data = request.get_json(silent=True) or {}
    rider_id = (data.get("riderId") or "").strip()
    if not rider_id:
        return jsonify({"error": "riderId is required."}), 400

    raw_fee = data.get("riderFee")
    try:
        rider_fee = int(raw_fee) if raw_fee is not None else 1500
    except (TypeError, ValueError):
        return jsonify({"error": "riderFee must be a valid integer."}), 400
    if rider_fee < 0:
        return jsonify({"error": "riderFee must be zero or positive."}), 400

    profile = RiderProfile.query.filter_by(user_id=rider_id).first()
    if not profile or profile.verification_status != "approved":
        return jsonify({"error": "Selected rider is not approved."}), 400

    pin = f"{1000 + secrets.randbelow(9000)}"
    assignment = DeliveryAssignment(
        id=f"del-{uuid.uuid4().hex[:8]}",
        order_id=order.id,
        rider_id=rider_id,
        status="assigned",
        delivery_pin=pin,
        rider_fee=rider_fee,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db.session.add(assignment)
    create_user_notification(
        user_id=order.user_id,
        title=f"Rider Assigned for {order.id}",
        message=f"Your delivery PIN is {pin}. Share it with your rider upon arrival.",
        category="order",
    )
    create_user_notification(
        user_id=rider_id,
        title="New Delivery Assignment",
        message=f"Order {order.id} assigned to you (Fee: ₦{rider_fee:,}).",
        category="order",
    )
    _log_admin_action("order.rider_assigned", "order", order.id, {"riderId": rider_id})
    db.session.commit()
    send_expo_push(
        profile.expo_push_token,
        title="New Delivery Assignment",
        body=f"Order {order.id} assigned to you (Fee: ₦{rider_fee:,}).",
        data={"type": "delivery_assigned", "deliveryId": assignment.id, "orderId": order.id},
    )
    return jsonify({
        "delivery": assignment.to_dict(include_pin=True),
        "riderOnline": profile.is_online,
    }), 201


@admin_bp.get("/deliveries")
@admin_required
def admin_list_deliveries():
    """List delivery assignments with optional status filter for dispatch & issue monitoring."""
    status_filter = (request.args.get("status") or "").strip().lower()
    query = DeliveryAssignment.query
    if status_filter:
        statuses = [s.strip() for s in status_filter.split(",") if s.strip()]
        if len(statuses) == 1:
            query = query.filter_by(status=statuses[0])
        elif statuses:
            query = query.filter(DeliveryAssignment.status.in_(statuses))

    rows = query.order_by(DeliveryAssignment.assigned_at.desc()).limit(100).all()
    results = []
    for row in rows:
        item = row.to_dict(include_pin=True)
        rider_user = db.session.get(User, row.rider_id)
        item["riderName"] = rider_user.full_name if rider_user else None
        item["riderPhone"] = rider_user.phone_number if rider_user else None
        results.append(item)
    return jsonify({"deliveries": results}), 200


@admin_bp.post("/deliveries/<delivery_id>/request-return")
@admin_required
def admin_request_return_to_hub(delivery_id: str):
    """Instruct the rider to return an undelivered paid package to Ikeja Dispatch Hub with a 4-digit return PIN."""
    delivery = db.session.get(DeliveryAssignment, delivery_id)
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if delivery.status in ("delivered", "rejected", "returned_to_hub"):
        return jsonify({
            "error": f"Cannot request return for a '{delivery.status}' delivery."
        }), 400

    now = datetime.now(timezone.utc)
    if delivery.status != "returning_to_hub" or not delivery.return_pin:
        delivery.return_pin = f"{1000 + secrets.randbelow(9000)}"
    delivery.status = "returning_to_hub"
    delivery.return_requested_at = delivery.return_requested_at or now

    create_user_notification(
        user_id=delivery.rider_id,
        title="Return Package to Hub",
        message=(
            f"Please return Order {delivery.order_id} to Shoply Express • Ikeja Dispatch Hub. "
            "Hub staff will give you a 4-digit Return PIN on handover."
        ),
        category="order",
    )
    order = db.session.get(Order, delivery.order_id)
    if order:
        create_user_notification(
            user_id=order.user_id,
            title=f"Order {order.id} Returning to Hub",
            message=(
                f"Your order {order.id} is being returned safely to the Shoply Dispatch Hub "
                "for verification and redelivery."
            ),
            category="order",
        )
    _log_admin_action(
        "order.return_to_hub_requested",
        "order",
        delivery.order_id,
        {"deliveryId": delivery.id, "riderId": delivery.rider_id},
    )
    db.session.commit()

    profile = RiderProfile.query.filter_by(user_id=delivery.rider_id).first()
    if profile and profile.expo_push_token:
        send_expo_push(
            profile.expo_push_token,
            title="Return Package to Hub",
            body=f"Please return Order {delivery.order_id} to Ikeja Dispatch Hub.",
            data={
                "type": "return_to_hub",
                "deliveryId": delivery.id,
                "orderId": delivery.order_id,
            },
        )
    return jsonify({"delivery": delivery.to_dict(include_pin=True)}), 200


@admin_bp.post("/deliveries/<delivery_id>/confirm-hub-return")
@admin_required
def admin_confirm_hub_return(delivery_id: str):
    """Confirm physical receipt of a returned package back at the Shoply Dispatch Hub."""
    delivery = db.session.get(DeliveryAssignment, delivery_id)
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if delivery.status not in ("issue_reported", "returning_to_hub"):
        return jsonify({
            "error": f"Cannot confirm hub return for a '{delivery.status}' delivery."
        }), 400

    delivery.status = "returned_to_hub"
    delivery.returned_to_hub_at = datetime.now(timezone.utc)
    order = db.session.get(Order, delivery.order_id)
    if order:
        create_user_notification(
            user_id=order.user_id,
            title=f"Order {order.id} Safe at Dispatch Hub",
            message=(
                f"Your order {order.id} has been safely received back at the Shoply Dispatch Hub. "
                "Our team will contact you to schedule redelivery."
            ),
            category="order",
        )
    create_user_notification(
        user_id=delivery.rider_id,
        title="Hub Return Confirmed",
        message=f"Return of Order {delivery.order_id} to Ikeja Dispatch Hub has been confirmed.",
        category="order",
    )
    _log_admin_action(
        "order.returned_to_hub",
        "order",
        delivery.order_id,
        {"deliveryId": delivery.id, "riderId": delivery.rider_id},
    )
    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=True)}), 200


@admin_bp.post("/deliveries/<delivery_id>/reassign")
@admin_required
def admin_reassign_delivery(delivery_id: str):
    """Cancel an issue-reported or stale assignment and dispatch a new approved rider."""
    current = db.session.get(DeliveryAssignment, delivery_id)
    if not current:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if current.status == "delivered":
        return jsonify({"error": "Delivered orders cannot be reassigned."}), 400

    data = request.get_json(silent=True) or {}
    rider_id = (data.get("riderId") or "").strip()
    if not rider_id:
        return jsonify({"error": "riderId is required."}), 400

    raw_fee = data.get("riderFee")
    try:
        rider_fee = int(raw_fee) if raw_fee is not None else current.rider_fee
    except (TypeError, ValueError):
        return jsonify({"error": "riderFee must be a valid integer."}), 400
    if rider_fee < 0:
        return jsonify({"error": "riderFee must be zero or positive."}), 400

    profile = RiderProfile.query.filter_by(user_id=rider_id).first()
    if not profile or profile.verification_status != "approved":
        return jsonify({"error": "Selected rider is not approved."}), 400

    current.status = "rejected"
    pin = f"{1000 + secrets.randbelow(9000)}"
    replacement = DeliveryAssignment(
        id=f"del-{uuid.uuid4().hex[:8]}",
        order_id=current.order_id,
        rider_id=rider_id,
        status="assigned",
        delivery_pin=pin,
        rider_fee=rider_fee,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db.session.add(replacement)

    order = db.session.get(Order, current.order_id)
    if order:
        create_user_notification(
            user_id=order.user_id,
            title=f"New Rider Assigned for {order.id}",
            message=f"A new rider has been dispatched. Your delivery PIN is {pin}.",
            category="order",
        )
    create_user_notification(
        user_id=rider_id,
        title="New Delivery Assignment",
        message=f"Order {current.order_id} reassigned to you (Fee: ₦{rider_fee:,}).",
        category="order",
    )

    _log_admin_action(
        "order.rider_reassigned",
        "order",
        current.order_id,
        {"previousDeliveryId": current.id, "newRiderId": rider_id},
    )
    db.session.commit()
    send_expo_push(
        profile.expo_push_token,
        title="New Delivery Assignment",
        body=f"Order {current.order_id} reassigned to you (Fee: ₦{rider_fee:,}).",
        data={
            "type": "delivery_assigned",
            "deliveryId": replacement.id,
            "orderId": current.order_id,
        },
    )
    return jsonify({"delivery": replacement.to_dict(include_pin=True)}), 201


@admin_bp.get("/rider-payouts")
@admin_required
def admin_list_rider_payouts():
    """List rider withdrawal payouts for admin financial auditing."""
    payouts = RiderPayout.query.order_by(RiderPayout.created_at.desc()).limit(100).all()
    results = []
    for p in payouts:
        item = p.to_dict()
        rider_user = db.session.get(User, p.rider_id)
        item["riderName"] = rider_user.full_name if rider_user else None
        item["riderEmail"] = rider_user.email if rider_user else None
        results.append(item)
    return jsonify({"payouts": results}), 200


def _refund_payout_once(payout: RiderPayout, title_prefix: str) -> None:
    """Credit a payout back to the rider wallet exactly once via a compensating refund tx."""
    rev_ref = f"REV-{payout.reference}"
    if RiderTransaction.query.filter_by(reference=rev_ref).first():
        return
    locked_profile = (
        db.session.query(RiderProfile)
        .filter_by(user_id=payout.rider_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not locked_profile:
        raise RuntimeError(
            f"RiderProfile missing for rider {payout.rider_id}; refusing to finalize without refund."
        )
    locked_profile.wallet_balance += payout.amount
    db.session.add(
        RiderTransaction(
            id=f"rtx-{uuid.uuid4().hex[:10]}",
            rider_id=payout.rider_id,
            type="refund",
            amount=payout.amount,
            currency="NGN",
            balance_after=locked_profile.wallet_balance,
            title=f"{title_prefix} {payout.reference}",
            reference=rev_ref,
            status="completed",
        )
    )


def _apply_transfer_outcome(payout: RiderPayout, tx_data: dict) -> str:
    """Apply a verified Paystack transfer outcome idempotently to a locked payout row."""
    now = datetime.now(timezone.utc)
    provider_status = str(tx_data.get("status") or "").lower()
    if provider_status:
        payout.provider_status = provider_status[:40]
    payout.verified_at = now

    # Conflicting outcome: provider says success for a payout we already refunded/rejected
    if provider_status == "success" and payout.status in ("failed", "reversed", "rejected"):
        db.session.add(
            AuditLog(
                id=f"aud-{uuid.uuid4().hex[:10]}",
                admin_id="system:paystack_verify",
                action="rider.payout_conflict_double_pay_risk",
                target_type="rider_payout",
                target_id=payout.id,
                details={
                    "reference": payout.reference,
                    "localStatus": payout.status,
                    "providerStatus": provider_status,
                    "amount": payout.amount,
                },
            )
        )
        logger.critical(
            "CONFLICT: Paystack reports success for already %s payout %s (ref=%s).",
            payout.status,
            payout.id,
            payout.reference,
        )
        return payout.status

    # Allow processing -> success | failed | reversed, AND success -> reversed
    if payout.status == "processing" and provider_status == "success":
        payout.status = "success"
        payout.processed_at = now
        rtx = RiderTransaction.query.filter_by(
            reference=payout.reference, type="withdrawal"
        ).first()
        if rtx:
            rtx.status = "completed"
    elif (
        (payout.status == "processing" and provider_status in ("failed", "reversed"))
        or (payout.status == "success" and provider_status == "reversed")
    ):
        payout.status = provider_status
        payout.processed_at = now
        reason = (
            tx_data.get("reason")
            or tx_data.get("gateway_response")
            or tx_data.get("message")
            or f"Paystack transfer {provider_status}"
        )
        payout.failure_reason = str(reason)[:500]
        rtx = RiderTransaction.query.filter_by(
            reference=payout.reference, type="withdrawal"
        ).first()
        if rtx:
            rtx.status = "failed"
        _refund_payout_once(payout, f"Refunded {provider_status} withdrawal")
    return payout.status


@admin_bp.post("/rider-payouts/<payout_id>/approve")
@admin_required
def admin_approve_rider_payout(payout_id: str):
    """Re-verify rider eligibility, bank ownership, and ledger balance, then initiate Paystack transfer outside the DB lock."""
    admin_id = get_jwt_identity()

    # Phase 1: atomic lock & re-verification, then copy fields to locals before commit
    payout = (
        db.session.query(RiderPayout)
        .filter_by(id=payout_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not payout:
        return jsonify({"error": "Payout request not found."}), 404
    if payout.status != "requested":
        return jsonify({
            "error": f"Only 'requested' payouts can be approved (current: '{payout.status}')."
        }), 400

    profile = (
        db.session.query(RiderProfile)
        .filter_by(user_id=payout.rider_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not profile or profile.verification_status != "approved":
        return jsonify({"error": "Rider account is not approved for payouts."}), 400

    bank = db.session.get(RiderBankAccount, payout.bank_account_id) if payout.bank_account_id else None
    if not bank or bank.rider_id != payout.rider_id:
        return jsonify({"error": "Verified payout bank account not found for this rider."}), 400

    ledger = compute_rider_ledger(payout.rider_id)
    if (
        ledger["ledgerBalance"] < 0
        or profile.wallet_balance < 0
        or profile.wallet_balance != ledger["ledgerBalance"]
    ):
        return jsonify({
            "error": "Ledger integrity check failed. Reconcile rider wallet before approving."
        }), 409

    net_amount = payout.net_amount if payout.net_amount else payout.amount - payout.fee
    if net_amount <= 0:
        return jsonify({"error": "Net payout amount must be greater than zero."}), 400

    now = datetime.now(timezone.utc)
    payout.status = "processing"
    payout.approved_by = admin_id
    payout.approved_at = now
    _log_admin_action(
        "rider.payout_approved",
        "rider_payout",
        payout.id,
        {"riderId": payout.rider_id, "amount": payout.amount, "fee": payout.fee, "netAmount": net_amount},
    )

    # Copy all needed fields into plain Python locals so commit never reopens a DB tx during HTTP
    payout_reference = payout.reference
    recipient_code = bank.paystack_recipient_code
    processing_snapshot = payout.to_dict()
    db.session.commit()

    # Phase 2: external Paystack transfer call OUTSIDE any DB lock
    try:
        transfer_res = initiate_transfer(
            amount_ngn=net_amount,
            recipient_code=recipient_code,
            reference=payout_reference,
            reason=f"Shoply Rider Payout ({payout_reference})",
        )
    except PaystackRejected as exc:
        # Double-check Paystack before refunding: if transfer exists, apply outcome instead of refunding!
        existing_tx = verify_transfer(payout_reference)
        locked = (
            db.session.query(RiderPayout)
            .filter_by(id=payout_id)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if existing_tx and locked:
            try:
                _apply_transfer_outcome(locked, existing_tx)
                db.session.commit()
            except RuntimeError as refund_exc:
                db.session.rollback()
                return jsonify({"error": str(refund_exc)}), 500
            return jsonify({
                "error": str(exc),
                "message": "Transfer found on Paystack; applied verified outcome instead of auto-refunding.",
                "payout": locked.to_dict(),
            }), 202
        if locked and locked.status == "processing":
            try:
                locked.status = "failed"
                locked.failure_reason = str(exc)[:500]
                locked.processed_at = datetime.now(timezone.utc)
                rtx = RiderTransaction.query.filter_by(
                    reference=locked.reference, type="withdrawal"
                ).first()
                if rtx:
                    rtx.status = "failed"
                _refund_payout_once(locked, "Failed payout refund")
                db.session.commit()
            except RuntimeError as refund_exc:
                db.session.rollback()
                return jsonify({"error": str(refund_exc)}), 500
        return jsonify({
            "error": str(exc),
            "payout": locked.to_dict() if locked else processing_snapshot,
        }), 400
    except Exception as exc:
        logger.exception("Ambiguous Paystack transfer error for payout %s (ref=%s)", payout_id, payout_reference)
        # Timeout, 5xx, malformed JSON, duplicate reference, or unexpected error -> NEVER auto-refund!
        return jsonify({
            "error": str(exc),
            "status": "processing",
            "message": "Transfer outcome is pending verification. Use Verify with Paystack before refunding.",
            "payout": processing_snapshot,
        }), 202

    locked = (
        db.session.query(RiderPayout)
        .filter_by(id=payout_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if locked:
        locked.paystack_transfer_code = transfer_res.get("transferCode")
        locked.provider_status = transfer_res.get("status", "processing")
        db.session.commit()
        return jsonify({"payout": locked.to_dict()}), 200
    return jsonify({"payout": processing_snapshot}), 200


@admin_bp.post("/rider-payouts/<payout_id>/reject")
@admin_required
def admin_reject_rider_payout(payout_id: str):
    """Reject a requested payout and return reserved funds via a compensating refund transaction."""
    admin_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()
    if not reason:
        return jsonify({"error": "Rejection reason is required."}), 400

    payout = (
        db.session.query(RiderPayout)
        .filter_by(id=payout_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not payout:
        return jsonify({"error": "Payout request not found."}), 404
    if payout.status != "requested":
        return jsonify({
            "error": f"Only 'requested' payouts can be rejected (current: '{payout.status}')."
        }), 400

    try:
        now = datetime.now(timezone.utc)
        payout.status = "rejected"
        payout.rejection_reason = reason[:500]
        payout.approved_by = admin_id
        payout.processed_at = now

        rtx = RiderTransaction.query.filter_by(
            reference=payout.reference, type="withdrawal"
        ).first()
        if rtx:
            rtx.status = "failed"

        _refund_payout_once(payout, "Rejected withdrawal")
        _log_admin_action(
            "rider.payout_rejected",
            "rider_payout",
            payout.id,
            {"riderId": payout.rider_id, "amount": payout.amount, "reason": reason[:200]},
        )
        db.session.commit()
    except RuntimeError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 500
    return jsonify({"payout": payout.to_dict()}), 200


@admin_bp.post("/rider-payouts/<payout_id>/verify")
@admin_required
def admin_verify_rider_payout(payout_id: str):
    """Query Paystack transfer verification OUTSIDE any DB lock to resolve stuck/ambiguous payouts."""
    payout = db.session.get(RiderPayout, payout_id)
    if not payout:
        return jsonify({"error": "Payout request not found."}), 404

    reference = payout.reference
    snapshot = payout.to_dict()
    db.session.commit()  # Ensure no transaction/lock is held across HTTP

    tx_data = verify_transfer(reference)
    if not tx_data:
        return jsonify({
            "error": "Unable to verify transfer with Paystack right now.",
            "payout": snapshot,
        }), 502

    locked = (
        db.session.query(RiderPayout)
        .filter_by(id=payout_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not locked:
        return jsonify({"error": "Payout request not found."}), 404

    try:
        _apply_transfer_outcome(locked, tx_data)
        db.session.commit()
    except RuntimeError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 500
    return jsonify({"payout": locked.to_dict()}), 200


@admin_bp.get("/rider-wallet/reconcile")
@admin_required
def admin_reconcile_rider_wallets():
    """Detect any drift between cached wallet_balance and authoritative ledger, plus stuck payouts."""
    profiles = RiderProfile.query.all()
    mismatches = []
    for profile in profiles:
        ledger = compute_rider_ledger(profile.user_id)
        if profile.wallet_balance != ledger["ledgerBalance"]:
            mismatches.append({
                "riderId": profile.user_id,
                "cachedWalletBalance": profile.wallet_balance,
                "ledgerBalance": ledger["ledgerBalance"],
                "drift": profile.wallet_balance - ledger["ledgerBalance"],
            })

    cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
    stuck_payouts = []
    for p in RiderPayout.query.filter_by(status="processing").all():
        anchor = p.approved_at or p.created_at
        if anchor.replace(tzinfo=timezone.utc) <= cutoff:
            stuck_payouts.append(p.to_dict())

    return jsonify({
        "healthy": len(mismatches) == 0 and len(stuck_payouts) == 0,
        "mismatches": mismatches,
        "stuckPayouts": stuck_payouts,
    }), 200


@admin_bp.post("/payments/reconcile-pending")
def admin_reconcile_pending_payments():
    """Option B sweep: verify processing payouts and pending Paystack order payments without holding locks during HTTP."""
    cron_secret = os.getenv("RECONCILE_CRON_SECRET", "").strip()
    header_secret = (request.headers.get("X-Cron-Secret") or "").strip()
    if cron_secret and header_secret and secrets.compare_digest(cron_secret, header_secret):
        pass
    else:
        from flask_jwt_extended import verify_jwt_in_request

        verify_jwt_in_request()
        user = db.session.get(User, get_jwt_identity())
        if not user or user.role != "admin":
            return jsonify({"error": "Admin access required."}), 403

    payout_targets = [
        (p.id, p.reference)
        for p in RiderPayout.query.filter_by(status="processing")
        .order_by(
            RiderPayout.verified_at.asc().nullsfirst(),
            RiderPayout.approved_at.asc().nullsfirst(),
            RiderPayout.created_at.asc(),
        )
        .limit(50)
        .all()
    ]
    order_targets = [
        (o.id, o.payment_reference, o.total)
        for o in Order.query.filter(
            Order.payment_status.in_(("pending", "failed")),
            Order.payment_reference.isnot(None),
        )
        .order_by(Order.created_at.desc())
        .limit(100)
        .all()
    ]
    db.session.commit()  # Release read transaction before external HTTP calls

    checked_payouts = 0
    resolved_payouts = 0
    for pid, reference in payout_targets:
        checked_payouts += 1
        tx_data = verify_transfer(reference)
        locked = (
            db.session.query(RiderPayout)
            .filter_by(id=pid)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if not locked:
            db.session.rollback()
            continue
        if tx_data:
            try:
                before = locked.status
                after = _apply_transfer_outcome(locked, tx_data)
                if before != after:
                    resolved_payouts += 1
                db.session.commit()
            except RuntimeError:
                db.session.rollback()
        else:
            # Rotate failed checks to the back of the queue so they don't starve newer payouts
            locked.verified_at = datetime.now(timezone.utc)
            db.session.commit()

    checked_orders = 0
    resolved_orders = 0
    for oid, pay_ref, expected_total in order_targets:
        checked_orders += 1
        tx_data = verify_transaction(pay_ref)
        if tx_data:
            status = str(tx_data.get("status") or "").lower()
            locked_order = (
                db.session.query(Order)
                .filter_by(id=oid)
                .populate_existing()
                .with_for_update()
                .first()
            )
            if not locked_order or locked_order.payment_status not in ("pending", "failed"):
                db.session.rollback()
                continue
            valid_amount = (
                status == "success"
                and tx_data.get("currency") == "NGN"
                and int(tx_data.get("amount") or 0) == expected_total * 100
            )
            if valid_amount and locked_order.status in ("Cancelled", "Expired"):
                locked_order.payment_status = "needs_refund"
                db.session.add(
                    AuditLog(
                        id=f"aud-{uuid.uuid4().hex[:10]}",
                        admin_id="system:reconcile_sweep",
                        action="order.late_payment_needs_refund",
                        target_type="order",
                        target_id=locked_order.id,
                        details={
                            "reference": pay_ref,
                            "orderStatus": locked_order.status,
                            "amount": expected_total,
                            "source": "reconcile_sweep",
                        },
                    )
                )
                resolved_orders += 1
                db.session.commit()
            elif valid_amount and locked_order.payment_status == "pending":
                locked_order.payment_status = "paid"
                resolved_orders += 1
                db.session.commit()
            elif valid_amount and locked_order.payment_status == "failed":
                locked_order.payment_status = "needs_refund"
                resolved_orders += 1
                db.session.commit()
            elif status == "failed" and locked_order.payment_status == "pending":
                locked_order.payment_status = "failed"
                resolved_orders += 1
                db.session.commit()
            else:
                db.session.rollback()

    return jsonify({
        "checkedPayouts": checked_payouts,
        "resolvedPayouts": resolved_payouts,
        "checkedOrders": checked_orders,
        "resolvedOrders": resolved_orders,
    }), 200


@admin_bp.get("/banners")
@admin_required
def admin_list_banners():
    """List all storefront banners."""
    banners = Banner.query.order_by(Banner.sort_order.asc()).all()
    return jsonify({"banners": [b.to_dict() for b in banners]}), 200


@admin_bp.post("/banners")
@admin_required
def admin_create_banner():
    """Create a new storefront banner."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    image_url = (data.get("imageUrl") or "").strip()
    if not title or not image_url:
        return jsonify({"error": "Title and imageUrl are required."}), 400

    banner = Banner(
        id=data.get("id") or f"ban-{uuid.uuid4().hex[:8]}",
        title=title,
        subtitle=(data.get("subtitle") or "").strip() or None,
        badge=(data.get("badge") or "").strip() or None,
        image_url=image_url,
        target_route=(data.get("targetRoute") or "products").strip(),
        is_active=bool(data.get("isActive", True)),
        sort_order=int(data.get("sortOrder") or 0),
    )
    db.session.add(banner)
    db.session.commit()
    return jsonify({"banner": banner.to_dict()}), 201


@admin_bp.patch("/banners/<banner_id>")
@admin_required
def admin_update_banner(banner_id: str):
    """Update or toggle a banner."""
    banner = db.session.get(Banner, banner_id)
    if not banner:
        return jsonify({"error": "Banner not found."}), 404

    data = request.get_json(silent=True) or {}
    if "title" in data:
        banner.title = data["title"].strip()
    if "subtitle" in data:
        banner.subtitle = (data["subtitle"] or "").strip() or None
    if "badge" in data:
        banner.badge = (data["badge"] or "").strip() or None
    if "imageUrl" in data:
        banner.image_url = data["imageUrl"].strip()
    if "targetRoute" in data:
        banner.target_route = data["targetRoute"].strip()
    if "isActive" in data:
        banner.is_active = bool(data["isActive"])
    if "sortOrder" in data:
        banner.sort_order = int(data["sortOrder"])

    db.session.commit()
    return jsonify({"banner": banner.to_dict()}), 200


@admin_bp.delete("/banners/<banner_id>")
@admin_required
def admin_delete_banner(banner_id: str):
    """Delete a storefront banner."""
    banner = db.session.get(Banner, banner_id)
    if not banner:
        return jsonify({"error": "Banner not found."}), 404
    db.session.delete(banner)
    db.session.commit()
    return jsonify({"deleted": True, "id": banner_id}), 200

