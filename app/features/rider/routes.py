from datetime import datetime, timedelta, timezone
from functools import wraps
import hashlib
import math
import os
import secrets
import uuid
from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models import (
    BankChangeOtp,
    DeliveryAssignment,
    Order,
    RiderBankAccount,
    RiderPayout,
    RiderProfile,
    RiderSupportTicket,
    RiderTransaction,
    User,
)
from app.features.auth.routes import EMAIL_REGEX, PHONE_REGEX, normalize_nigeria_phone
from app.features.notifications.routes import create_user_notification
from app.services.notifications_sender import send_otp_email
from app.services.paystack_transfers import (
    calculate_paystack_transfer_fee,
    create_transfer_recipient,
    initiate_transfer,
    list_nigerian_banks,
    resolve_bank_account,
)
from app.services.supabase_storage import create_signed_upload_url

rider_bp = Blueprint("rider", __name__)

ALLOWED_VEHICLE_TYPES = {"motorcycle", "bicycle", "car", "van"}
ALLOWED_STATUS_TRANSITIONS = {
    "accepted": {"picked_up", "in_transit"},
    "picked_up": {"in_transit"},
}
MAX_PIN_ATTEMPTS = 5


def _is_owned_storage_path(user_id: str, path: str | None) -> bool:
    if not path:
        return False
    clean = path.strip()
    return clean.startswith(f"{user_id}/") and ".." not in clean


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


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
    vehicle_model = (data.get("vehicleModel") or "").strip()[:100] or None
    plate_number = (data.get("plateNumber") or "").strip().upper() or None
    city = (data.get("city") or "").strip()[:80] or None
    emergency_contact = (data.get("emergencyContact") or "").strip()[:40] or None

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
    if vehicle_type not in ALLOWED_VEHICLE_TYPES:
        return jsonify({
            "error": "Invalid vehicleType. Choose from: motorcycle, bicycle, car, van."
        }), 400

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
        vehicle_model=vehicle_model,
        plate_number=plate_number,
        city=city,
        emergency_contact=emergency_contact,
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


@rider_bp.get("/stats")
@rider_required
def get_rider_stats():
    """Return DB-aggregated delivery counts and earnings summary for the rider."""
    user_id = get_jwt_identity()
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    completed_count = (
        db.session.query(db.func.count(DeliveryAssignment.id))
        .filter_by(rider_id=user_id, status="delivered")
        .scalar()
        or 0
    )
    active_count = (
        db.session.query(db.func.count(DeliveryAssignment.id))
        .filter(
            DeliveryAssignment.rider_id == user_id,
            DeliveryAssignment.status.in_(["assigned", "accepted", "picked_up", "in_transit"]),
        )
        .scalar()
        or 0
    )
    return jsonify({
        "completedDeliveries": completed_count,
        "activeDeliveries": active_count,
        "totalEarnings": profile.total_earnings,
        "walletBalance": profile.wallet_balance,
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
    raw_lat = data.get("lat")
    raw_lng = data.get("lng")
    if raw_lat is None or raw_lng is None:
        return jsonify({"error": "lat and lng are required."}), 400

    try:
        lat = float(raw_lat)
        lng = float(raw_lng)
    except (TypeError, ValueError):
        return jsonify({"error": "lat and lng must be valid numbers."}), 400

    if (
        not math.isfinite(lat)
        or not math.isfinite(lng)
        or not (-90.0 <= lat <= 90.0)
        or not (-180.0 <= lng <= 180.0)
    ):
        return jsonify({"error": "lat must be between -90 and 90 and lng between -180 and 180."}), 400

    profile.current_lat = lat
    profile.current_lng = lng
    profile.last_location_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"riderProfile": profile.to_dict()}), 200


@rider_bp.post("/device-token")
@rider_required
def register_device_token():
    """Register or update the rider's Expo push notification token."""
    user_id = get_jwt_identity()
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    data = request.get_json(silent=True) or {}
    token = (data.get("expoPushToken") or "").strip()
    if not token or len(token) > 200:
        return jsonify({"error": "Valid expoPushToken is required."}), 400

    profile.expo_push_token = token
    db.session.commit()
    return jsonify({"message": "Device token registered.", "expoPushToken": token}), 200


@rider_bp.post("/uploads/sign")
@limiter.limit("20 per minute")
@rider_required
def sign_rider_upload():
    """Generate a Supabase Storage signed upload URL for rider KYC or POD images."""
    user_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    purpose = (data.get("purpose") or "kyc").strip().lower()
    doc_type = (data.get("docType") or "doc").strip().lower()
    content_type = (data.get("contentType") or "").strip().lower()

    try:
        signed = create_signed_upload_url(
            purpose=purpose,
            owner_id=user_id,
            doc_type=doc_type,
            content_type=content_type,
        )
        return jsonify(signed), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503


@rider_bp.patch("/kyc")
@rider_required
def submit_rider_kyc():
    """Save uploaded Supabase Storage KYC document paths and mark application pending review."""
    user_id = get_jwt_identity()
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    data = request.get_json(silent=True) or {}
    field_map = {
        "idDocumentPath": "id_document_path",
        "driversLicensePath": "drivers_license_path",
        "vehicleInsurancePath": "vehicle_insurance_path",
        "selfiePath": "selfie_path",
    }

    updated = False
    for json_key, attr_name in field_map.items():
        raw_val = data.get(json_key)
        if raw_val is not None:
            val = str(raw_val).strip()
            if val and not _is_owned_storage_path(user_id, val):
                return jsonify({"error": f"Invalid storage path for {json_key}."}), 400
            setattr(profile, attr_name, val or None)
            updated = True

    if not updated:
        return jsonify({"error": "At least one KYC document path is required."}), 400

    profile.kyc_submitted_at = datetime.now(timezone.utc)
    profile.verification_status = "pending"
    profile.rejection_reason = None
    profile.is_online = False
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


@rider_bp.get("/deliveries/<delivery_id>")
@rider_required
def get_rider_delivery(delivery_id: str):
    """Fetch a single delivery assignment belonging to the authenticated rider."""
    user_id = get_jwt_identity()
    delivery = DeliveryAssignment.query.filter_by(id=delivery_id, rider_id=user_id).first()
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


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

    expires_at = _ensure_utc(delivery.expires_at)
    if expires_at and datetime.now(timezone.utc) > expires_at:
        return jsonify({"error": "Delivery assignment offer has expired."}), 400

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
    """Advance delivery along valid state transitions (completion requires PIN)."""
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

    allowed_next = ALLOWED_STATUS_TRANSITIONS.get(delivery.status, set())
    if new_status not in allowed_next:
        return jsonify({
            "error": f"Cannot transition delivery from '{delivery.status}' to '{new_status}'."
        }), 400

    now = datetime.now(timezone.utc)
    delivery.status = new_status
    if new_status == "picked_up":
        delivery.picked_up_at = now
    elif new_status == "in_transit":
        delivery.in_transit_at = now

    if delivery.order:
        was_in_transit = delivery.order.status == "In Transit"
        if new_status == "picked_up":
            delivery.order.status = "In Transit"
            delivery.order.timeline_step = 3
            create_user_notification(
                user_id=delivery.order.user_id,
                title=f"Order {delivery.order.id} Out for Delivery",
                message=f"Your rider has picked up order {delivery.order.id} and is on the way to you.",
                category="order",
            )
        elif new_status == "in_transit":
            delivery.order.status = "In Transit"
            delivery.order.timeline_step = 3
            if not was_in_transit:
                create_user_notification(
                    user_id=delivery.order.user_id,
                    title=f"Order {delivery.order.id} Out for Delivery",
                    message=f"Your rider is on the way with order {delivery.order.id}.",
                    category="order",
                )

    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


@rider_bp.post("/deliveries/<delivery_id>/complete")
@limiter.limit("10 per minute")
@rider_required
def complete_delivery(delivery_id: str):
    """Verify the customer's 4-digit delivery PIN and mark the delivery completed."""
    user_id = get_jwt_identity()
    delivery = (
        db.session.query(DeliveryAssignment)
        .filter_by(id=delivery_id, rider_id=user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if delivery.status == "delivered":
        return jsonify({"error": "Delivery is already completed."}), 400
    if delivery.status not in ("picked_up", "in_transit"):
        return jsonify({
            "error": f"Cannot complete delivery in '{delivery.status}' state."
        }), 400
    if delivery.pin_attempts >= MAX_PIN_ATTEMPTS:
        return jsonify({
            "error": "Delivery PIN locked after too many failed attempts. Contact dispatch."
        }), 423

    data = request.get_json(silent=True) or {}
    pin = (data.get("pin") or "").strip()
    pod_path = (data.get("podPhotoPath") or "").strip() or None
    if pod_path and not _is_owned_storage_path(user_id, pod_path):
        return jsonify({"error": "Invalid proof-of-delivery storage path."}), 400

    if not pin or not secrets.compare_digest(pin, delivery.delivery_pin or ""):
        delivery.pin_attempts += 1
        db.session.commit()
        if delivery.pin_attempts >= MAX_PIN_ATTEMPTS:
            return jsonify({
                "error": "Delivery PIN locked after too many failed attempts. Contact dispatch."
            }), 423
        remaining = MAX_PIN_ATTEMPTS - delivery.pin_attempts
        return jsonify({
            "error": f"Invalid customer delivery PIN. {remaining} attempt(s) remaining."
        }), 400

    delivery.status = "delivered"
    delivery.delivered_at = datetime.now(timezone.utc)
    if pod_path:
        delivery.pod_photo_path = pod_path

    profile = (
        db.session.query(RiderProfile)
        .filter_by(user_id=user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if profile:
        profile.total_earnings += delivery.rider_fee
        profile.wallet_balance += delivery.rider_fee
        db.session.add(
            RiderTransaction(
                id=f"rtx-{uuid.uuid4().hex[:10]}",
                rider_id=user_id,
                type="earning",
                amount=delivery.rider_fee,
                currency="NGN",
                balance_after=profile.wallet_balance,
                title=f"Delivery #{delivery.order_id[:8].upper()}",
                reference=delivery.id,
                delivery_id=delivery.id,
                status="completed",
            )
        )

    if delivery.order:
        delivery.order.status = "Delivered"
        delivery.order.timeline_step = 4
        create_user_notification(
            user_id=delivery.order.user_id,
            title=f"Order {delivery.order.id} Delivered",
            message=f"Your order {delivery.order.id} has been delivered!",
            category="order",
        )

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Delivery earning has already been recorded."}), 409
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


@rider_bp.post("/deliveries/<delivery_id>/issue")
@rider_required
def report_delivery_issue(delivery_id: str):
    """Report a delivery problem to administrators."""
    user_id = get_jwt_identity()
    delivery = DeliveryAssignment.query.filter_by(id=delivery_id, rider_id=user_id).first()
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if delivery.status in ("delivered", "rejected"):
        return jsonify({
            "error": f"Cannot report an issue on a '{delivery.status}' delivery."
        }), 400

    data = request.get_json(silent=True) or {}
    note = (data.get("note") or "").strip()
    if not note:
        return jsonify({"error": "Issue note is required."}), 400

    delivery.status = "issue_reported"
    delivery.issue_note = note
    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


MIN_WITHDRAWAL_NGN = 500
DAILY_WITHDRAWAL_LIMIT_NGN = 50000


def compute_rider_ledger(user_id: str) -> dict:
    """Compute authoritative rider financial figures directly from the ledger and payouts."""
    txs = RiderTransaction.query.filter_by(rider_id=user_id).all()
    payouts = RiderPayout.query.filter_by(rider_id=user_id).all()

    total_earnings = sum(
        t.amount for t in txs if t.type in ("earning", "bonus") and t.status == "completed"
    )
    pending_earnings = sum(
        t.amount for t in txs if t.type in ("earning", "bonus") and t.status == "processing"
    )
    refund_refs = {
        t.reference for t in txs if t.type == "refund" and t.status != "failed"
    }
    credits = sum(
        t.amount for t in txs if t.type in ("earning", "bonus", "refund") and t.status != "failed"
    )
    debits = sum(
        t.amount
        for t in txs
        if t.type in ("withdrawal", "deduction")
        and (t.status != "failed" or f"REV-{t.reference}" in refund_refs)
    )
    ledger_balance = credits - debits

    reserved_funds = sum(
        p.amount for p in payouts if p.status in ("requested", "processing")
    )
    successful_withdrawals = sum(p.amount for p in payouts if p.status == "success")
    failed_withdrawals = sum(
        p.amount for p in payouts if p.status in ("failed", "reversed", "rejected")
    )

    start_of_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    withdrawn_today = sum(
        p.amount
        for p in payouts
        if p.status in ("requested", "processing", "success")
        and p.created_at.replace(tzinfo=timezone.utc) >= start_of_day
    )
    remaining_daily_limit = max(DAILY_WITHDRAWAL_LIMIT_NGN - withdrawn_today, 0)

    return {
        "ledgerBalance": ledger_balance,
        "totalEarnings": total_earnings,
        "pendingEarnings": pending_earnings,
        "reservedFunds": reserved_funds,
        "successfulWithdrawals": successful_withdrawals,
        "failedWithdrawals": failed_withdrawals,
        "dailyWithdrawalLimit": DAILY_WITHDRAWAL_LIMIT_NGN,
        "withdrawnToday": withdrawn_today,
        "remainingDailyLimit": remaining_daily_limit,
    }


def _hash_otp(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _verify_bank_change_otp(rider_id: str, action: str, otp_code: str) -> tuple[bool, str | None]:
    """Verify a 6-digit email OTP for bank account additions or default changes."""
    code = (otp_code or "").strip()
    if not code:
        return False, "Email OTP code is required to change bank account details."

    record = (
        BankChangeOtp.query.filter_by(rider_id=rider_id, action=action, used_at=None)
        .order_by(BankChangeOtp.created_at.desc())
        .first()
    )
    if not record:
        return False, "No active verification code found. Request a new email OTP."

    now = datetime.now(timezone.utc)
    expires = record.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < now:
        return False, "Verification code has expired. Request a new email OTP."
    if record.attempts >= 5:
        return False, "Too many invalid OTP attempts. Request a new email OTP."

    if not secrets.compare_digest(_hash_otp(code), record.code_hash):
        record.attempts += 1
        db.session.commit()
        return False, "Invalid email verification code."

    record.used_at = now
    return True, None


@rider_bp.post("/deliveries/<delivery_id>/confirm-hub-return")
@rider_required
def rider_confirm_hub_return(delivery_id: str):
    """Confirm package handover back at Ikeja Dispatch Hub using the 4-digit Hub Return PIN."""
    user_id = get_jwt_identity()
    delivery = DeliveryAssignment.query.filter_by(id=delivery_id, rider_id=user_id).first()
    if not delivery:
        return jsonify({"error": "Delivery assignment not found."}), 404
    if delivery.status == "returned_to_hub":
        return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200
    if delivery.status != "returning_to_hub":
        return jsonify({
            "error": f"Cannot confirm hub return from '{delivery.status}' state."
        }), 400

    data = request.get_json(silent=True) or {}
    return_pin = (data.get("returnPin") or "").strip()
    if not return_pin or not delivery.return_pin or not secrets.compare_digest(
        return_pin, delivery.return_pin
    ):
        return jsonify({
            "error": "Invalid Hub Return PIN. Ask dispatch staff at the hub for the 4-digit PIN."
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
    db.session.commit()
    return jsonify({"delivery": delivery.to_dict(include_pin=False)}), 200


@rider_bp.get("/wallet")
@rider_required
def get_rider_wallet():
    """Return the rider's categorized ledger balances, payout history, and transactions."""
    user_id = get_jwt_identity()
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    ledger = compute_rider_ledger(user_id)
    txs = (
        RiderTransaction.query.filter_by(rider_id=user_id)
        .order_by(RiderTransaction.created_at.desc())
        .limit(50)
        .all()
    )
    payouts = (
        RiderPayout.query.filter_by(rider_id=user_id)
        .order_by(RiderPayout.created_at.desc())
        .limit(20)
        .all()
    )
    available_balance = min(profile.wallet_balance, ledger["ledgerBalance"])
    return jsonify({
        "currency": "NGN",
        "walletBalance": available_balance,
        "availableBalance": available_balance,
        **ledger,
        "transactions": [t.to_dict() for t in txs],
        "payouts": [p.to_dict() for p in payouts],
    }), 200


@rider_bp.post("/banks/request-otp")
@limiter.limit("5 per minute")
@rider_required
def request_bank_change_otp():
    """Send a 6-digit email OTP before adding or changing a payout bank account."""
    user_id = get_jwt_identity()
    user = db.session.get(User, user_id)
    if not user or not user.email:
        return jsonify({
            "error": "A verified email address is required on your account to change bank details."
        }), 400

    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "add_bank").strip().lower()
    if action not in ("add_bank", "set_default"):
        return jsonify({"error": "Invalid action. Allowed: add_bank, set_default."}), 400

    now = datetime.now(timezone.utc)
    BankChangeOtp.query.filter_by(rider_id=user_id, action=action, used_at=None).update(
        {"used_at": now}
    )
    code = f"{secrets.randbelow(900000) + 100000}"
    record = BankChangeOtp(
        id=f"botp-{uuid.uuid4().hex[:10]}",
        rider_id=user_id,
        action=action,
        code_hash=_hash_otp(code),
        expires_at=now + timedelta(minutes=10),
    )
    db.session.add(record)
    db.session.commit()
    send_otp_email(user.email, code)
    return jsonify({
        "sent": True,
        "action": action,
        "message": "A 6-digit verification code has been sent to your email address.",
    }), 200


@rider_bp.get("/banks/list")
@rider_required
def list_supported_banks():
    """Return supported Nigerian banks for rider payouts."""
    return jsonify({"banks": list_nigerian_banks()}), 200


@rider_bp.get("/banks")
@rider_required
def list_rider_banks():
    """List saved payout bank accounts (masked) for the authenticated rider."""
    user_id = get_jwt_identity()
    accounts = (
        RiderBankAccount.query.filter_by(rider_id=user_id)
        .order_by(RiderBankAccount.created_at.desc())
        .all()
    )
    return jsonify({"bankAccounts": [a.to_dict() for a in accounts]}), 200


@rider_bp.post("/banks")
@limiter.limit("10 per minute")
@rider_required
def add_rider_bank():
    """Verify and save a Nigerian bank account as a Paystack transfer recipient."""
    user_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    bank_code = (data.get("bankCode") or "").strip()
    bank_name = (data.get("bankName") or "").strip()
    account_number = (data.get("accountNumber") or "").strip()
    account_name = (data.get("accountName") or "").strip()
    otp_code = (data.get("otpCode") or "").strip()

    if not bank_code or not bank_name:
        return jsonify({"error": "bankCode and bankName are required."}), 400
    if len(account_number) != 10 or not account_number.isdigit():
        return jsonify({"error": "Account number must be 10 digits."}), 400

    # OTP is only required when updating/adding another payout bank, not for initial setup
    has_existing = RiderBankAccount.query.filter_by(rider_id=user_id).first() is not None
    if has_existing:
        has_active_otp = (
            BankChangeOtp.query.filter_by(rider_id=user_id, action="add_bank", used_at=None).first()
            is not None
        )
        is_prod = os.getenv("FLASK_ENV", "").strip().lower() == "production"
        if is_prod or os.getenv("RESEND_API_KEY", "").strip() or has_active_otp or otp_code:
            ok, err_msg = _verify_bank_change_otp(user_id, "add_bank", otp_code)
            if not ok:
                return jsonify({"error": err_msg}), 400

    paystack_live = bool(os.getenv("PAYSTACK_SECRET_KEY", "").strip())
    try:
        resolved_name = resolve_bank_account(account_number, bank_code)
        if paystack_live and not resolved_name:
            return jsonify({"error": "Could not verify bank account name with Paystack."}), 400
        final_name = resolved_name or account_name
        if not final_name:
            return jsonify({"error": "accountName is required."}), 400
        recipient_code = create_transfer_recipient(
            name=final_name,
            account_number=account_number,
            bank_code=bank_code,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 502

    account = RiderBankAccount(
        id=f"bnk-{uuid.uuid4().hex[:8]}",
        rider_id=user_id,
        bank_code=bank_code,
        bank_name=bank_name,
        account_number=account_number,
        account_name=final_name,
        paystack_recipient_code=recipient_code,
        is_default=not has_existing,
    )
    db.session.add(account)
    db.session.commit()
    return jsonify({"bankAccount": account.to_dict()}), 201


@rider_bp.get("/banks/resolve")
@limiter.limit("20 per minute")
@rider_required
def resolve_rider_bank():
    """Resolve a Nigerian bank account holder name via Paystack."""
    bank_code = (request.args.get("bankCode") or "").strip()
    account_number = (request.args.get("accountNumber") or "").strip()
    if not bank_code:
        return jsonify({"error": "bankCode is required."}), 400
    if len(account_number) != 10 or not account_number.isdigit():
        return jsonify({"error": "Account number must be 10 digits."}), 400

    try:
        account_name = resolve_bank_account(account_number, bank_code)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 502

    return jsonify({
        "accountName": account_name,
        "bankCode": bank_code,
        "accountNumber": f"******{account_number[-4:]}",
    }), 200


@rider_bp.delete("/banks/<bank_id>")
@rider_required
def delete_rider_bank(bank_id: str):
    """Delete a payout bank account owned by the authenticated rider."""
    user_id = get_jwt_identity()
    account = RiderBankAccount.query.filter_by(id=bank_id, rider_id=user_id).first()
    if not account:
        return jsonify({"error": "Bank account not found."}), 404

    active_payout = RiderPayout.query.filter(
        RiderPayout.bank_account_id == bank_id,
        RiderPayout.status.in_(("requested", "processing")),
    ).first()
    if active_payout:
        return jsonify({
            "error": "Cannot delete a bank account with a pending or processing withdrawal."
        }), 409

    was_default = account.is_default
    db.session.delete(account)
    db.session.flush()
    if was_default:
        next_account = (
            RiderBankAccount.query.filter_by(rider_id=user_id)
            .order_by(RiderBankAccount.created_at.desc())
            .first()
        )
        if next_account:
            next_account.is_default = True
    db.session.commit()
    return jsonify({"deleted": True, "id": bank_id}), 200


@rider_bp.patch("/banks/<bank_id>/default")
@rider_required
def set_default_rider_bank(bank_id: str):
    """Mark one of the rider's saved bank accounts as default (OTP-protected)."""
    user_id = get_jwt_identity()
    account = RiderBankAccount.query.filter_by(id=bank_id, rider_id=user_id).first()
    if not account:
        return jsonify({"error": "Bank account not found."}), 404

    data = request.get_json(silent=True) or {}
    otp_code = (data.get("otpCode") or "").strip()
    has_active_otp = (
        BankChangeOtp.query.filter_by(rider_id=user_id, action="set_default", used_at=None).first()
        is not None
    )
    is_prod = os.getenv("FLASK_ENV", "").strip().lower() == "production"
    if is_prod or os.getenv("RESEND_API_KEY", "").strip() or has_active_otp or otp_code:
        ok, err_msg = _verify_bank_change_otp(user_id, "set_default", otp_code)
        if not ok:
            return jsonify({"error": err_msg}), 400

    RiderBankAccount.query.filter_by(rider_id=user_id).update({"is_default": False})
    account.is_default = True
    db.session.commit()
    return jsonify({"bankAccount": account.to_dict()}), 200


@rider_bp.post("/withdrawals")
@limiter.limit("5 per minute")
@rider_required
def create_rider_withdrawal():
    """Reserve funds for an idempotent withdrawal request awaiting admin approval."""
    user_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    idempotency_key = (
        request.headers.get("Idempotency-Key") or data.get("idempotencyKey") or ""
    ).strip()
    if not idempotency_key:
        return jsonify({"error": "Idempotency-Key header is required."}), 400

    profile = (
        db.session.query(RiderProfile)
        .filter_by(user_id=user_id)
        .with_for_update()
        .first()
    )
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    existing_payout = RiderPayout.query.filter_by(
        idempotency_key=idempotency_key,
        rider_id=user_id,
    ).first()
    if existing_payout:
        return jsonify({
            "payout": existing_payout.to_dict(),
            "walletBalance": profile.wallet_balance,
        }), 200

    try:
        amount = int(data.get("amount") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "amount must be a valid integer."}), 400

    if amount < MIN_WITHDRAWAL_NGN:
        return jsonify({"error": f"Minimum withdrawal is ₦{MIN_WITHDRAWAL_NGN:,}."}), 400

    ledger = compute_rider_ledger(user_id)
    available_balance = min(profile.wallet_balance, ledger["ledgerBalance"])
    if amount > available_balance:
        return jsonify({"error": "Insufficient available wallet balance."}), 400

    if amount > ledger["remainingDailyLimit"]:
        return jsonify({
            "error": (
                f"Daily withdrawal limit is ₦{DAILY_WITHDRAWAL_LIMIT_NGN:,}. "
                f"Remaining today: ₦{ledger['remainingDailyLimit']:,}."
            )
        }), 400

    fee = calculate_paystack_transfer_fee(amount)
    net_amount = amount - fee
    if net_amount <= 0:
        return jsonify({"error": "Withdrawal amount must exceed the transfer fee."}), 400

    bank_account_id = (data.get("bankAccountId") or "").strip()
    bank_account = RiderBankAccount.query.filter_by(
        id=bank_account_id,
        rider_id=user_id,
    ).first()
    if not bank_account:
        return jsonify({"error": "Selected bank account not found."}), 404

    reference = f"WD-{uuid.uuid4().hex[:10].upper()}"
    profile.wallet_balance -= amount
    payout = RiderPayout(
        id=f"pay-{uuid.uuid4().hex[:8]}",
        rider_id=user_id,
        bank_account_id=bank_account.id,
        amount=amount,
        fee=fee,
        net_amount=net_amount,
        status="requested",
        idempotency_key=idempotency_key,
        reference=reference,
    )
    tx = RiderTransaction(
        id=f"rtx-{uuid.uuid4().hex[:10]}",
        rider_id=user_id,
        type="withdrawal",
        amount=amount,
        currency="NGN",
        balance_after=profile.wallet_balance,
        title=f"Withdrawal to {bank_account.bank_name}",
        reference=reference,
        status="processing",
    )
    db.session.add(payout)
    db.session.add(tx)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = RiderPayout.query.filter_by(
            idempotency_key=idempotency_key,
            rider_id=user_id,
        ).first()
        fresh_profile = RiderProfile.query.filter_by(user_id=user_id).first()
        if existing:
            return jsonify({
                "payout": existing.to_dict(),
                "walletBalance": fresh_profile.wallet_balance if fresh_profile else 0,
            }), 200
        return jsonify({"error": "Duplicate withdrawal request."}), 409

    return jsonify({
        "payout": payout.to_dict(),
        "walletBalance": profile.wallet_balance,
        "transaction": tx.to_dict(),
    }), 201


@rider_bp.patch("/vehicle")
@rider_required
def update_rider_vehicle():
    """Update the authenticated rider's vehicle details, city, and emergency contact."""
    user_id = get_jwt_identity()
    profile = RiderProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        return jsonify({"error": "Rider profile not found."}), 404

    data = request.get_json(silent=True) or {}
    if "vehicleType" in data and data["vehicleType"]:
        v_type = str(data["vehicleType"]).strip().lower()
        if v_type not in ALLOWED_VEHICLE_TYPES:
            return jsonify({
                "error": "Invalid vehicleType. Choose from: motorcycle, bicycle, car, van."
            }), 400
        profile.vehicle_type = v_type

    if "vehicleModel" in data:
        profile.vehicle_model = str(data["vehicleModel"] or "").strip()[:100] or None

    if "plateNumber" in data:
        profile.plate_number = str(data["plateNumber"] or "").strip().upper() or None

    if "city" in data:
        profile.city = str(data["city"] or "").strip()[:80] or None

    if "emergencyContact" in data:
        profile.emergency_contact = str(data["emergencyContact"] or "").strip()[:40] or None

    db.session.commit()
    return jsonify({"riderProfile": profile.to_dict()}), 200


@rider_bp.get("/support-tickets")
@rider_required
def list_rider_tickets():
    """List support tickets opened by the authenticated rider."""
    user_id = get_jwt_identity()
    tickets = (
        RiderSupportTicket.query.filter_by(rider_id=user_id)
        .order_by(RiderSupportTicket.created_at.desc())
        .limit(50)
        .all()
    )
    return jsonify({"tickets": [t.to_dict() for t in tickets]}), 200


@rider_bp.post("/support-tickets")
@rider_required
def create_rider_ticket():
    """Create a support ticket for the authenticated rider."""
    user_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    subject = (data.get("subject") or "").strip()
    message = (data.get("message") or "").strip()
    delivery_id = (data.get("deliveryId") or "").strip() or None

    if not subject or not message:
        return jsonify({"error": "subject and message are required."}), 400

    ticket = RiderSupportTicket(
        id=f"tkt-{uuid.uuid4().hex[:8]}",
        rider_id=user_id,
        subject=subject[:160],
        message=message,
        delivery_id=delivery_id,
    )
    db.session.add(ticket)
    db.session.commit()
    return jsonify({"ticket": ticket.to_dict()}), 201

