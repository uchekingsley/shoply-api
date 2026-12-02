import re
import uuid
from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required

from app.extensions import db, limiter
from app.models import User

auth_bp = Blueprint("auth", __name__)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_REGEX = re.compile(r"^(\+?234|0)[789][01]\d{8}$")


def normalize_nigeria_phone(raw: str) -> str:
    cleaned = raw.replace(" ", "").replace("-", "").strip()
    if cleaned.startswith("0") and len(cleaned) == 11:
        return "+234" + cleaned[1:]
    if cleaned.startswith("234") and len(cleaned) == 13:
        return "+" + cleaned
    return cleaned


@auth_bp.post("/register")
@limiter.limit("10 per minute")
def register():
    """Register a new Shoply customer account and issue a JWT access token."""
    data = request.get_json(silent=True) or {}

    full_name = (data.get("fullName") or "").strip()
    email = (data.get("email") or "").strip().lower() or None
    raw_phone = (data.get("phoneNumber") or "").strip() or None
    phone = normalize_nigeria_phone(raw_phone) if raw_phone else None
    password = data.get("password") or ""

    if not full_name:
        return jsonify({"error": "Full name is required."}), 400
    if not email and not phone:
        return jsonify({"error": "Provide an email address or phone number."}), 400
    if email and not EMAIL_REGEX.match(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    if phone and not PHONE_REGEX.match(phone):
        return jsonify({"error": "Please enter a valid Nigerian phone number (e.g. 08031234567)."}), 400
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
    )
    user.set_password(password)

    db.session.add(user)
    db.session.commit()

    access_token = create_access_token(identity=user.id)
    return jsonify({"accessToken": access_token, "user": user.to_dict()}), 201


@auth_bp.post("/login")
@limiter.limit("10 per minute")
def login():
    """Authenticate an existing customer by email or phone and return a JWT."""
    data = request.get_json(silent=True) or {}

    identifier = (
        data.get("identifier") or data.get("email") or data.get("phoneNumber") or ""
    ).strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"error": "Email/phone and password are required."}), 400

    user = None
    if "@" in identifier:
        user = User.query.filter_by(email=identifier.lower()).first()
    else:
        norm_phone = normalize_nigeria_phone(identifier)
        user = User.query.filter(
            (User.phone_number == norm_phone) | (User.phone_number == identifier)
        ).first()

    if not user or not user.check_password(password):
        return jsonify({"error": "Invalid credentials."}), 401

    access_token = create_access_token(identity=user.id)
    return jsonify({"accessToken": access_token, "user": user.to_dict()}), 200


@auth_bp.get("/me")
@jwt_required()
def get_current_user():
    """Return the authenticated customer's profile and saved addresses."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": "User account not found."}), 404

    return jsonify({"user": user.to_dict()}), 200


# In-memory OTP store: { user_id: (code, expires_at_epoch) }
_RESET_CODES: dict[str, tuple[str, float]] = {}


def _find_user_by_identifier(identifier: str) -> User | None:
    ident = (identifier or "").strip()
    if not ident:
        return None
    if "@" in ident:
        return User.query.filter_by(email=ident.lower()).first()
    normalized = normalize_nigeria_phone(ident)
    return User.query.filter_by(phone_number=normalized).first()


@auth_bp.post("/forgot-password")
@limiter.limit("5 per minute")
def forgot_password():
    """Generate a 6-digit password reset code for an email or Nigerian phone."""
    import random
    import time

    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or "").strip()
    if not identifier:
        return jsonify({"error": "Please enter your email or phone number."}), 400

    user = _find_user_by_identifier(identifier)
    if not user:
        return jsonify({
            "message": "If an account matches that email or phone, a 6-digit reset code has been sent.",
        }), 200

    code = f"{random.randint(100000, 999999)}"
    _RESET_CODES[user.id] = (code, time.time() + 15 * 60)

    return jsonify({
        "message": "A 6-digit reset code has been generated.",
        "demoCode": code,
    }), 200


@auth_bp.post("/verify-reset-code")
@limiter.limit("10 per minute")
def verify_reset_code():
    """Verify a 6-digit password reset code."""
    import time

    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or "").strip()
    code = (data.get("code") or "").strip()

    if not identifier or not code:
        return jsonify({"error": "Identifier and 6-digit code are required."}), 400

    user = _find_user_by_identifier(identifier)
    entry = _RESET_CODES.get(user.id) if user else None
    if not entry or entry[0] != code or time.time() > entry[1]:
        return jsonify({"error": "Invalid or expired reset code."}), 400

    return jsonify({"valid": True}), 200


@auth_bp.post("/reset-password")
@limiter.limit("5 per minute")
def reset_password():
    """Reset password using a valid 6-digit code."""
    import time

    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or "").strip()
    code = (data.get("code") or "").strip()
    new_password = data.get("newPassword") or ""

    if not identifier or not code or len(new_password) < 6:
        return jsonify({"error": "Valid identifier, code, and password (min 6 chars) are required."}), 400

    user = _find_user_by_identifier(identifier)
    entry = _RESET_CODES.get(user.id) if user else None
    if not entry or entry[0] != code or time.time() > entry[1]:
        return jsonify({"error": "Invalid or expired reset code."}), 400

    user.password_hash = generate_password_hash(new_password)
    db.session.commit()
    _RESET_CODES.pop(user.id, None)

    return jsonify({"message": "Password reset successful. You can now sign in."}), 200



@auth_bp.patch("/me")
@jwt_required()
def update_current_user():
    """Update the authenticated customer's profile details."""
    user_id = get_jwt_identity()
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User account not found."}), 404

    data = request.get_json(silent=True) or {}
    first_name = (data.get("firstName") or "").strip()
    last_name = (data.get("lastName") or "").strip()
    full_name = (data.get("fullName") or "").strip()

    if first_name or last_name:
        user.full_name = f"{first_name} {last_name}".strip()
    elif full_name:
        user.full_name = full_name

    if "email" in data and data["email"]:
        new_email = data["email"].strip().lower()
        if not EMAIL_REGEX.match(new_email):
            return jsonify({"error": "Please enter a valid email address."}), 400
        existing = User.query.filter(User.email == new_email, User.id != user_id).first()
        if existing:
            return jsonify({"error": "Email is already in use."}), 409
        user.email = new_email

    if "phoneNumber" in data and data["phoneNumber"]:
        norm_phone = normalize_nigeria_phone(data["phoneNumber"])
        if not PHONE_REGEX.match(norm_phone):
            return jsonify({"error": "Please enter a valid Nigerian phone number."}), 400
        existing = User.query.filter(User.phone_number == norm_phone, User.id != user_id).first()
        if existing:
            return jsonify({"error": "Phone number is already in use."}), 409
        user.phone_number = norm_phone

    db.session.commit()
    return jsonify({"user": user.to_dict()}), 200


# In-memory OTP store: { user_id: (code, expires_at_epoch) }
_RESET_CODES: dict[str, tuple[str, float]] = {}


def _find_user_by_identifier(identifier: str) -> User | None:
    ident = (identifier or "").strip()
    if not ident:
        return None
    if "@" in ident:
        return User.query.filter_by(email=ident.lower()).first()
    normalized = normalize_nigeria_phone(ident)
    return User.query.filter_by(phone_number=normalized).first()


@auth_bp.post("/forgot-password")
@limiter.limit("5 per minute")
def forgot_password():
    """Generate a 6-digit password reset code for an email or Nigerian phone."""
    import random
    import time

    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or "").strip()
    if not identifier:
        return jsonify({"error": "Please enter your email or phone number."}), 400

    user = _find_user_by_identifier(identifier)
    if not user:
        return jsonify({
            "message": "If an account matches that email or phone, a 6-digit reset code has been sent.",
        }), 200

    code = f"{random.randint(100000, 999999)}"
    _RESET_CODES[user.id] = (code, time.time() + 15 * 60)

    return jsonify({
        "message": "A 6-digit reset code has been generated.",
        "demoCode": code,
    }), 200


@auth_bp.post("/verify-reset-code")
@limiter.limit("10 per minute")
def verify_reset_code():
    """Verify a 6-digit password reset code."""
    import time

    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or "").strip()
    code = (data.get("code") or "").strip()

    if not identifier or not code:
        return jsonify({"error": "Identifier and 6-digit code are required."}), 400

    user = _find_user_by_identifier(identifier)
    entry = _RESET_CODES.get(user.id) if user else None
    if not entry or entry[0] != code or time.time() > entry[1]:
        return jsonify({"error": "Invalid or expired reset code."}), 400

    return jsonify({"valid": True}), 200


@auth_bp.post("/reset-password")
@limiter.limit("5 per minute")
def reset_password():
    """Reset password using a valid 6-digit code."""
    import time

    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or "").strip()
    code = (data.get("code") or "").strip()
    new_password = data.get("newPassword") or ""

    if not identifier or not code or len(new_password) < 6:
        return jsonify({"error": "Valid identifier, code, and password (min 6 chars) are required."}), 400

    user = _find_user_by_identifier(identifier)
    entry = _RESET_CODES.get(user.id) if user else None
    if not entry or entry[0] != code or time.time() > entry[1]:
        return jsonify({"error": "Invalid or expired reset code."}), 400

    user.password_hash = generate_password_hash(new_password)
    db.session.commit()
    _RESET_CODES.pop(user.id, None)

    return jsonify({"message": "Password reset successful. You can now sign in."}), 200
