from datetime import datetime, timezone

from app.extensions import db


class CartItemModel(db.Model):
    """Server-side persisted cart line for authenticated users (PRD Rule 12)."""

    __tablename__ = "cart_items"

    id = db.Column(db.String(128), primary_key=True)  # e.g. usr1_prod1_var1
    user_id = db.Column(
        db.String(64), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id = db.Column(
        db.String(64), db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    variation_id = db.Column(
        db.String(64), db.ForeignKey("product_variations.id", ondelete="SET NULL"), nullable=True
    )
    quantity = db.Column(db.Integer, default=1, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    product = db.relationship("Product")
    variation = db.relationship("ProductVariation")


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.String(32), primary_key=True)  # e.g. SHP-90421
    user_id = db.Column(
        db.String(64), db.ForeignKey("users.id"), nullable=False, index=True
    )
    status = db.Column(db.String(32), default="Processing", nullable=False)
    timeline_step = db.Column(db.Integer, default=1, nullable=False)
    payment_method = db.Column(db.String(32), nullable=False)  # card | transfer | cod
    payment_label = db.Column(db.String(80), nullable=False)
    payment_status = db.Column(db.String(32), default="pending", nullable=False)  # pending | paid | failed | cod
    payment_reference = db.Column(db.String(100), unique=True, nullable=True, index=True)
    # Snapshot of delivery address at purchase time so later edits don't alter past receipts
    delivery_address_snapshot = db.Column(db.JSON, nullable=False)
    subtotal = db.Column(db.Integer, nullable=False)
    discount = db.Column(db.Integer, default=0, nullable=False)
    delivery_fee = db.Column(db.Integer, default=0, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    promo_code = db.Column(db.String(32), nullable=True)
    return_reason = db.Column(db.String(64), nullable=True)
    return_note = db.Column(db.Text, nullable=True)
    return_photos = db.Column(db.JSON, nullable=True)
    return_requested_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    user = db.relationship("User", back_populates="orders")
    items = db.relationship(
        "OrderItem", back_populates="order", cascade="all, delete-orphan"
    )

    def _active_rider_summary(self) -> str | None:
        if self.status == "Cancelled":
            return None
        from app.features.auth.models import User

        deliveries = sorted(
            (d for d in (self.deliveries or []) if d.status != "rejected"),
            key=lambda d: d.assigned_at,
            reverse=True,
        )
        active = deliveries[0] if deliveries else None
        if not active:
            return None
        rider_user = db.session.get(User, active.rider_id)
        if not rider_user:
            return None
        if rider_user.phone_number:
            return f"{rider_user.full_name} ({rider_user.phone_number})"
        return rider_user.full_name

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "createdAt": self.created_at.isoformat(),
            "status": self.status,
            "timelineStep": self.timeline_step,
            "estimatedDelivery": (
                "Delivered"
                if self.status == "Delivered"
                else "Cancelled"
                if self.status == "Cancelled"
                else "Arriving Today, 2:00 – 5:00 PM"
            ),
            "courierHub": "Shoply Express • Ikeja Dispatch Hub",
            "riderInfo": self._active_rider_summary(),
            "paymentMethod": self.payment_method,
            "paymentLabel": self.payment_label,
            "paymentStatus": self.payment_status,
            "paymentReference": self.payment_reference,
            "deliveryAddress": self.delivery_address_snapshot,
            "items": [item.to_dict() for item in self.items],
            "subtotal": self.subtotal,
            "discount": self.discount,
            "deliveryFee": self.delivery_fee,
            "total": self.total,
            "promoCode": self.promo_code,
            "returnReason": self.return_reason,
            "returnNote": self.return_note,
            "returnPhotos": list(self.return_photos or []),
            "returnRequestedAt": (
                self.return_requested_at.isoformat() if self.return_requested_at else None
            ),
        }


class OrderItem(db.Model):
    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    order_id = db.Column(
        db.String(32), db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id = db.Column(db.String(64), nullable=False)
    product_name = db.Column(db.String(200), nullable=False)
    variation_name = db.Column(db.String(160), nullable=True)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Integer, nullable=False)
    subtotal = db.Column(db.Integer, nullable=False)
    image = db.Column(db.String(500), nullable=True)

    order = db.relationship("Order", back_populates="items")

    def to_dict(self) -> dict:
        return {
            "productId": self.product_id,
            "productName": self.product_name,
            "variationName": self.variation_name,
            "quantity": self.quantity,
            "unitPrice": self.unit_price,
            "subtotal": self.subtotal,
            "image": self.image,
        }



class WishlistItem(db.Model):
    __tablename__ = "wishlist_items"

    id = db.Column(db.String(128), primary_key=True)  # f"{user_id}_{product_id}"
    user_id = db.Column(
        db.String(64), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id = db.Column(
        db.String(64), db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    product = db.relationship("Product")


class ProductReview(db.Model):
    __tablename__ = "product_reviews"

    id = db.Column(db.String(64), primary_key=True)
    product_id = db.Column(
        db.String(64), db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(
        db.String(64), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    user_name = db.Column(db.String(120), nullable=False)
    rating = db.Column(db.Integer, nullable=False)  # 1-5
    comment = db.Column(db.Text, nullable=False)
    is_verified_purchase = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "productId": self.product_id,
            "userId": self.user_id,
            "userName": self.user_name,
            "rating": self.rating,
            "comment": self.comment,
            "isVerifiedPurchase": self.is_verified_purchase,
            "createdAt": self.created_at.isoformat(),
        }


class PromoCode(db.Model):
    __tablename__ = "promo_codes"

    code = db.Column(db.String(40), primary_key=True)
    discount_type = db.Column(db.String(16), nullable=False)  # percent | fixed
    discount_value = db.Column(db.Integer, nullable=False)
    min_subtotal = db.Column(db.Integer, default=0, nullable=False)
    max_uses = db.Column(db.Integer, nullable=True)
    uses_count = db.Column(db.Integer, default=0, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    def compute_discount(self, subtotal: float) -> tuple[bool, float, str]:
        if not self.is_active:
            return False, 0, "This promo code is inactive."
        if self.expires_at:
            exp = self.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > exp:
                return False, 0, "This promo code has expired."
        if self.max_uses is not None and self.uses_count >= self.max_uses:
            return False, 0, "This promo code has reached its usage limit."
        if subtotal < self.min_subtotal:
            return (
                False,
                0,
                f"{self.code} requires a minimum subtotal of ₦{self.min_subtotal:,}.",
            )
        if self.discount_type == "percent":
            discount = round(subtotal * (self.discount_value / 100.0), 2)
            return True, discount, f"{self.discount_value}% discount applied!"
        discount = float(self.discount_value)
        return True, discount, f"₦{self.discount_value:,} discount applied!"

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "discountType": self.discount_type,
            "discountValue": self.discount_value,
            "minSubtotal": self.min_subtotal,
            "maxUses": self.max_uses,
            "usesCount": self.uses_count,
            "expiresAt": self.expires_at.isoformat() if self.expires_at else None,
            "isActive": self.is_active,
        }


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(
        db.String(64), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(32), default="order", nullable=False)  # order | promo | system
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "message": self.message,
            "category": self.category,
            "isRead": self.is_read,
            "createdAt": self.created_at.isoformat(),
        }


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.String(64), primary_key=True)
    admin_id = db.Column(db.String(64), nullable=False, index=True)
    admin_email = db.Column(db.String(160), nullable=True)
    action = db.Column(db.String(64), nullable=False)
    target_type = db.Column(db.String(64), nullable=False)
    target_id = db.Column(db.String(64), nullable=True)
    details = db.Column(db.JSON, nullable=True)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "adminId": self.admin_id,
            "adminEmail": self.admin_email,
            "action": self.action,
            "targetType": self.target_type,
            "targetId": self.target_id,
            "details": self.details,
            "createdAt": self.created_at.isoformat(),
        }
