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

