import uuid
from flask import Blueprint, jsonify
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models import Notification

notifications_bp = Blueprint("notifications", __name__)


def create_user_notification(user_id: str, title: str, message: str, category: str = "order") -> None:
    """Create a notification row for a customer."""
    notif = Notification(
        id=f"notif-{uuid.uuid4().hex[:10]}",
        user_id=user_id,
        title=title,
        message=message,
        category=category,
    )
    db.session.add(notif)


@notifications_bp.get("")
@jwt_required()
def list_notifications():
    """List authenticated user's notifications, newest first."""
    user_id = get_jwt_identity()
    items = (
        Notification.query.filter_by(user_id=user_id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    unread_count = sum(1 for n in items if not n.is_read)
    return jsonify({
        "notifications": [n.to_dict() for n in items],
        "unreadCount": unread_count,
    }), 200


@notifications_bp.patch("/<notif_id>/read")
@jwt_required()
def mark_notification_read(notif_id: str):
    """Mark a single notification as read."""
    user_id = get_jwt_identity()
    notif = Notification.query.filter_by(id=notif_id, user_id=user_id).first()
    if not notif:
        return jsonify({"error": "Notification not found."}), 404

    notif.is_read = True
    db.session.commit()
    return jsonify({"notification": notif.to_dict()}), 200


@notifications_bp.patch("/read-all")
@jwt_required()
def mark_all_notifications_read():
    """Mark all notifications for the current user as read."""
    user_id = get_jwt_identity()
    Notification.query.filter_by(user_id=user_id, is_read=False).update({"is_read": True})
    db.session.commit()
    return jsonify({"updated": True}), 200

