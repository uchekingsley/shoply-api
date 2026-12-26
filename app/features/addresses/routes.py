import uuid
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.features.auth.routes import PHONE_REGEX, normalize_nigeria_phone
from app.models import DeliveryAddress

addresses_bp = Blueprint("addresses", __name__)


@addresses_bp.get("")
@jwt_required()
def list_addresses():
    """List all saved Nigerian delivery addresses for the logged-in user."""
    user_id = get_jwt_identity()
    addresses = (
        DeliveryAddress.query.filter_by(user_id=user_id)
        .order_by(DeliveryAddress.is_default.desc())
        .all()
    )
    return jsonify({"addresses": [a.to_dict() for a in addresses]}), 200


@addresses_bp.post("")
@jwt_required()
def create_address():
    """Add a new delivery address for the logged-in user."""
    user_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}

    required = ["fullName", "phoneNumber", "state", "cityOrLGA", "streetAddress"]
    for field in required:
        if not (data.get(field) or "").strip():
            return jsonify({"error": f"{field} is required."}), 400

    norm_phone = normalize_nigeria_phone(data["phoneNumber"])
    if not PHONE_REGEX.match(norm_phone):
        return jsonify({"error": "Please enter a valid Nigerian phone number (e.g. 08031234567)."}), 400

    existing_count = DeliveryAddress.query.filter_by(user_id=user_id).count()
    should_be_default = bool(data.get("isDefault")) or existing_count == 0

    if should_be_default:
        DeliveryAddress.query.filter_by(user_id=user_id, is_default=True).update(
            {"is_default": False}
        )

    address = DeliveryAddress(
        id=f"addr-{uuid.uuid4().hex[:8]}",
        user_id=user_id,
        full_name=data["fullName"].strip(),
        phone_number=norm_phone,
        state=data["state"].strip(),
        city_or_lga=data["cityOrLGA"].strip(),
        street_address=data["streetAddress"].strip(),
        building_details=(data.get("buildingDetails") or "").strip() or None,
        landmark=(data.get("landmark") or "").strip() or None,
        is_default=should_be_default,
    )

    db.session.add(address)
    db.session.commit()

    return jsonify({"address": address.to_dict()}), 201


@addresses_bp.patch("/<address_id>/default")
@jwt_required()
def set_default_address(address_id: str):
    """Mark one of the user's addresses as their default delivery destination."""
    user_id = get_jwt_identity()
    target = DeliveryAddress.query.filter_by(id=address_id, user_id=user_id).first()
    if not target:
        return jsonify({"error": "Address not found."}), 404

    DeliveryAddress.query.filter_by(user_id=user_id, is_default=True).update(
        {"is_default": False}
    )
    target.is_default = True
    db.session.commit()

    return jsonify({"address": target.to_dict()}), 200


@addresses_bp.delete("/<address_id>")
@jwt_required()
def delete_address(address_id: str):
    """Delete a saved address, promoting another if the default was removed."""
    user_id = get_jwt_identity()
    target = DeliveryAddress.query.filter_by(id=address_id, user_id=user_id).first()
    if not target:
        return jsonify({"error": "Address not found."}), 404

    was_default = target.is_default
    db.session.delete(target)
    db.session.flush()

    if was_default:
        next_addr = DeliveryAddress.query.filter_by(user_id=user_id).first()
        if next_addr:
            next_addr.is_default = True

    db.session.commit()
    return jsonify({"deleted": True, "id": address_id}), 200

