from datetime import datetime, timezone
from functools import wraps
import uuid
from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required

from app.extensions import db, limiter
from app.models import DeliveryAssignment, Order, RiderProfile, User
from app.features.auth.routes import EMAIL_REGEX, PHONE_REGEX, normalize_nigeria_phone
from app.features.notifications.routes import create_user_notification

rider_bp = Blueprint("rider", __name__)


def rider_required(fn):
    """Ensure the authenticated user has role == 'rider'."""

    @wraps(fn)
    @jwt_required()
    def wrapper(*args, **kwargs):
        user_id = get_jwt_identity()
        user = db.session.get(User, user_id)
        if not user or user.role != "rider":
            return jsonify({"error": "Rider access required."}), 403
        return fn(*args, **kwargs)

    return wrapper


@rider_bp.post("/register")
@limiter.limit("10 per minute")
def register_rider():
    """Register a new Shoply rider account (pending admin verification)."""
    data = request.get_json(silent=True) or {}
    first_name = (data.get("firstName") or "").strip()
    last_name = (data.get("lastName") or "").strip()
    full_name = f"{first_name} {last_name}".strip() or (data.get("fullName") or "").strip()
    email = (data.get("email") or "").strip().lower() or None
    raw_phone = (data.get("phoneNumber") or "").strip() or None
    phone = normalize_nigeria_phone(raw_phone) if raw_phone else None
    password = data.get("password") or ""
    vehicle_type = (data.get("vehicleType") or "motorcycle").strip().lower()
    plate_number = (data.get("plateNumber") or "").strip().upper() or None

    if not full_name:
        return jsonify({"error": "First name and last name are required."}), 400
    if not email and not phone:
        return jsonify({"error": "Provide an email address or phone number."}), 400
    if email and not EMAIL_REGEX.match(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    if phone and not PHONE_REGEX.match(phone):
        return jsonify({"error": "Please enter a valid Nigerian phone number."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400

    if email and User.query.filter_by(email=email).first():
        return jsonify({"error": "An account with this email already exists."}), 409
    if phone and User.query.filter_by(phone_number=phone).first():
        return jsonify({"error": "An account with this phone number already exists."}), 409

    user = User(
        id=f"usr-{uuid.uuid4().hex[:10]}",
        full_name=full_name,
        email=email,
        phone_number=phone,
        role="rider",
    )
    user.set_password(password)
    db.session.add(user)

    profile = RiderProfile(
        id=f"rid-{uuid.uuid4().hex[:8]}",
        user_id=user.id,
        vehicle_type=vehicle_type,
        plate_number=plate_number,
        verification_status="pending",
    )
    db.session.add(profile)
    db.session.commit()

    access_token = create_access_token(identity=user.id)
    return jsonify({
        "accessToken": access_token,
        "user": user.to_dict(),
        "riderProfile": profile.to_dict(),
    }), 201


@rider_bp.get("/me")
@rider_required
def get_rider_me():
    """Return the authenticated rider's user info and RiderProfile."""
    user_id = get_jwt_identity()
    user = db.session.get(User, user_id)
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    return jsonify({
        "user": user.to_dict() if user else None,
        "riderProfile": profile.to_dict() if profile else None,
    }), 200


@rider_bp.patch("/availability")
@rider_required
def toggle_availability():
    """Toggle rider online/offline status (only approved riders can go online)."""
    user_id = get_jwt_identity()
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    data = request.get_json(silent=True) or {}
    is_online = bool(data.get("isOnline"))
    if is_online and profile.verification_status != "approved":
        return jsonify({
            "error": f"Cannot go online while verification status is '{profile.verification_status}'."
        }), 403

    profile.is_online = is_online
    db.session.commit()
    return jsonify({"riderProfile": profile.to_dict()}), 200


@rider_bp.patch("/location")
@rider_required
def update_location():
    """Update the rider's current GPS coordinates."""
    user_id = get_jwt_identity()
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    data = request.get_json(silent=True) or {}
    lat = data.get("lat")
    lng = data.get("lng")
    if lat is None or lng is None:
        return jsonify({"error": "lat and lng are required."}), 400

    profile.current_lat = float(lat)
    profile.current_lng = float(lng)
    profile.last_location_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"riderProfile": profile.to_dict()}), 200


@rider_bp.get("/deliveries")
@rider_required
def list_rider_deliveries():
    """List delivery assignments for the authenticated rider."""
    user_id = get_jwt_identity()
    deliveries = (
        DeliveryAssignment.query.filter_by(rider_id=user_id)
        .order_by(DeliveryAssignment.assigned_at.desc())
        .limit(50)
        .all()
    )
    return jsonify({"deliveries": [d.to_dict(include_pin=False) for d in deliveries]}), 200


@rider_bp.post("/deliveries/<delivery_id>/accept")
@rider_required
def accept_delivery(delivery_id: str):
    """Accept an assigned delivery."""
    user_id = get_jwt_identity()
    delivery = DeliveryAssignment.query.filter_by(id=delivery_id, rider_id=user_id).first()
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if delivery.status != "assigned":
        return jsonify({"error": f"Cannot accept delivery in '{delivery.status}' state."}), 400

    delivery.status = "accepted"
    delivery.accepted_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


@rider_bp.post("/deliveries/<delivery_id>/reject")
@rider_required
def reject_delivery(delivery_id: str):
    """Reject an assigned delivery."""
    user_id = get_jwt_identity()
    delivery = DeliveryAssignment.query.filter_by(id=delivery_id, rider_id=user_id).first()
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if delivery.status != "assigned":
        return jsonify({"error": f"Cannot reject delivery in '{delivery.status}' state."}), 400

    delivery.status = "rejected"
    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


@rider_bp.patch("/deliveries/<delivery_id>/status")
@rider_required
def update_delivery_status(delivery_id: str):
    """Advance delivery to picked_up or in_transit (completion requires PIN)."""
    user_id = get_jwt_identity()
    delivery = DeliveryAssignment.query.filter_by(id=delivery_id, rider_id=user_id).first()
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404

    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip().lower()
    if new_status not in ("picked_up", "in_transit"):
        return jsonify({
            "error": "Allowed statuses here: picked_up, in_transit. Use /complete with PIN to finish."
        }), 400

    delivery.status = new_status
    if delivery.order:
        if new_status == "picked_up":
            delivery.order.status = "Shipped"
            delivery.order.timeline_step = 2
        elif new_status == "in_transit":
            delivery.order.status = "In Transit"
            delivery.order.timeline_step = 3
        create_user_notification(
            user_id=delivery.order.user_id,
            title=f"Order {delivery.order.id} {delivery.order.status}",
            message=f"Your rider updated order {delivery.order.id} to {delivery.order.status}.",
            category="order",
        )

    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


@rider_bp.post("/deliveries/<delivery_id>/complete")
@rider_required
def complete_delivery(delivery_id: str):
    """Verify the customer's 4-digit delivery PIN and mark the delivery completed."""
    user_id = get_jwt_identity()
    delivery = DeliveryAssignment.query.filter_by(id=delivery_id, rider_id=user_id).first()
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if delivery.status == "delivered":
        return jsonify({"error": "Delivery is already completed."}), 400

    data = request.get_json(silent=True) or {}
    pin = (data.get("pin") or "").strip()
    if not pin or pin != delivery.delivery_pin:
        return jsonify({"error": "Invalid customer delivery PIN."}), 400

    delivery.status = "delivered"
    delivery.delivered_at = datetime.now(timezone.utc)

    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if profile:
        profile.total_earnings += delivery.rider_fee

    if delivery.order:
        delivery.order.status = "Delivered"
        delivery.order.timeline_step = 4
        create_user_notification(
            user_id=delivery.order.user_id,
            title=f"Order {delivery.order.id} Delivered",
            message=f"Your order {delivery.order.id} has been delivered!",
            category="order",
        )

    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


@rider_bp.post("/deliveries/<delivery_id>/issue")
@rider_required
def report_delivery_issue(delivery_id: str):
    """Report a delivery problem to administrators."""
    user_id = get_jwt_identity()
    delivery = DeliveryAssignment.query.filter_by(id=delivery_id, rider_id=user_id).first()
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404

    data = request.get_json(silent=True) or {}
    note = (data.get("note") or "").strip()
    if not note:
        return jsonify({"error": "Issue note is required."}), 400

    delivery.status = "issue_reported"
    delivery.issue_note = note
    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200

