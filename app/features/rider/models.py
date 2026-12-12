from datetime import datetime, timezone
from app.extensions import db


class RiderProfile(db.Model):
    __tablename__ = "rider_profiles"

    id = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(
        db.String(64),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    vehicle_type = db.Column(db.String(32), default="motorcycle", nullable=False)
    plate_number = db.Column(db.String(32), nullable=True)
    verification_status = db.Column(
        db.String(24), default="pending", nullable=False
    )  # pending | approved | rejected | suspended
    is_online = db.Column(db.Boolean, default=False, nullable=False)
    current_lat = db.Column(db.Float, nullable=True)
    current_lng = db.Column(db.Float, nullable=True)
    last_location_at = db.Column(db.DateTime, nullable=True)
    total_earnings = db.Column(db.Integer, default=0, nullable=False)  # NGN
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    user = db.relationship("User", backref=db.backref("rider_profile", uselist=False))

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "userId": self.user_id,
            "fullName": self.user.full_name if self.user else None,
            "email": self.user.email if self.user else None,
            "phoneNumber": self.user.phone_number if self.user else None,
            "vehicleType": self.vehicle_type,
            "plateNumber": self.plate_number,
            "verificationStatus": self.verification_status,
            "isOnline": self.is_online,
            "currentLat": self.current_lat,
            "currentLng": self.current_lng,
            "lastLocationAt": (
                self.last_location_at.isoformat() if self.last_location_at else None
            ),
            "totalEarnings": self.total_earnings,
            "createdAt": self.created_at.isoformat(),
        }


class DeliveryAssignment(db.Model):
    __tablename__ = "delivery_assignments"

    id = db.Column(db.String(64), primary_key=True)
    order_id = db.Column(
        db.String(32),
        db.ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rider_id = db.Column(
        db.String(64),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = db.Column(
        db.String(32), default="assigned", nullable=False
    )  # assigned | accepted | rejected | picked_up | in_transit | delivered | issue_reported
    delivery_pin = db.Column(db.String(8), nullable=False)
    rider_fee = db.Column(db.Integer, default=1500, nullable=False)  # NGN
    issue_note = db.Column(db.Text, nullable=True)
    assigned_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )
    accepted_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)

    order = db.relationship("Order", backref=db.backref("deliveries", lazy=True))

    def to_dict(self, include_pin: bool = False) -> dict:
        data = {
            "id": self.id,
            "orderId": self.order_id,
            "riderId": self.rider_id,
            "status": self.status,
            "riderFee": self.rider_fee,
            "issueNote": self.issue_note,
            "assignedAt": self.assigned_at.isoformat(),
            "acceptedAt": self.accepted_at.isoformat() if self.accepted_at else None,
            "deliveredAt": self.delivered_at.isoformat() if self.delivered_at else None,
            "order": self.order.to_dict() if self.order else None,
        }
        if include_pin:
            data["deliveryPin"] = self.delivery_pin
        return data

