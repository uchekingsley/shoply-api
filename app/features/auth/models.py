from datetime import datetime, timezone
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.String(64), primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=True, index=True)
    phone_number = db.Column(db.String(32), unique=True, nullable=True, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(24), default="customer", nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # Relationships
    addresses = db.relationship(
        "DeliveryAddress", back_populates="user", cascade="all, delete-orphan"
    )
    orders = db.relationship("Order", back_populates="user", lazy="dynamic")

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def to_dict(self) -> dict:
        addr_list = [a.to_dict() for a in self.addresses]
        default_addr = next((a["id"] for a in addr_list if a["isDefault"]), None)
        return {
            "id": self.id,
            "fullName": self.full_name,
            "email": self.email,
            "phoneNumber": self.phone_number,
            "role": self.role,
            "isGuest": False,
            "addresses": addr_list,
            "defaultAddressId": default_addr,
        }


class DeliveryAddress(db.Model):
    __tablename__ = "delivery_addresses"

    id = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(
        db.String(64), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    full_name = db.Column(db.String(120), nullable=False)
    phone_number = db.Column(db.String(32), nullable=False)
    state = db.Column(db.String(64), nullable=False)
    city_or_lga = db.Column(db.String(100), nullable=False)
    street_address = db.Column(db.String(255), nullable=False)
    building_details = db.Column(db.String(160), nullable=True)
    landmark = db.Column(db.String(160), nullable=True)
    is_default = db.Column(db.Boolean, default=False, nullable=False)

    user = db.relationship("User", back_populates="addresses")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "fullName": self.full_name,
            "phoneNumber": self.phone_number,
            "state": self.state,
            "cityOrLGA": self.city_or_lga,
            "streetAddress": self.street_address,
            "buildingDetails": self.building_details,
            "landmark": self.landmark,
            "isDefault": self.is_default,
        }

