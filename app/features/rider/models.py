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
    vehicle_model = db.Column(db.String(100), nullable=True)
    plate_number = db.Column(db.String(32), nullable=True)
    city = db.Column(db.String(80), nullable=True)
    emergency_contact = db.Column(db.String(40), nullable=True)
    verification_status = db.Column(
        db.String(24), default="pending", nullable=False
    )  # pending | approved | rejected | suspended
    is_online = db.Column(db.Boolean, default=False, nullable=False)
    current_lat = db.Column(db.Float, nullable=True)
    current_lng = db.Column(db.Float, nullable=True)
    last_location_at = db.Column(db.DateTime, nullable=True)
    expo_push_token = db.Column(db.String(200), nullable=True)
    id_document_path = db.Column(db.String(255), nullable=True)
    drivers_license_path = db.Column(db.String(255), nullable=True)
    vehicle_insurance_path = db.Column(db.String(255), nullable=True)
    selfie_path = db.Column(db.String(255), nullable=True)
    rejection_reason = db.Column(db.Text, nullable=True)
    kyc_submitted_at = db.Column(db.DateTime, nullable=True)
    total_earnings = db.Column(db.Integer, default=0, nullable=False)  # NGN
    wallet_balance = db.Column(db.Integer, default=0, nullable=False)  # NGN available to withdraw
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
            "vehicleModel": self.vehicle_model,
            "plateNumber": self.plate_number,
            "city": self.city,
            "emergencyContact": self.emergency_contact,
            "verificationStatus": self.verification_status,
            "rejectionReason": self.rejection_reason,
            "idDocumentPath": self.id_document_path,
            "driversLicensePath": self.drivers_license_path,
            "vehicleInsurancePath": self.vehicle_insurance_path,
            "selfiePath": self.selfie_path,
            "kycSubmittedAt": (
                self.kyc_submitted_at.isoformat() if self.kyc_submitted_at else None
            ),
            "isOnline": self.is_online,
            "currentLat": self.current_lat,
            "currentLng": self.current_lng,
            "lastLocationAt": (
                self.last_location_at.isoformat() if self.last_location_at else None
            ),
            "totalEarnings": self.total_earnings,
            "walletBalance": self.wallet_balance,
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
    )  # assigned | accepted | rejected | picked_up | in_transit | delivered | issue_reported | returning_to_hub | returned_to_hub
    delivery_pin = db.Column(db.String(8), nullable=False)
    pin_attempts = db.Column(db.Integer, default=0, nullable=False)
    return_pin = db.Column(db.String(8), nullable=True)
    rider_fee = db.Column(db.Integer, default=1500, nullable=False)  # NGN
    issue_note = db.Column(db.Text, nullable=True)
    pod_photo_path = db.Column(db.String(255), nullable=True)
    assigned_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )
    expires_at = db.Column(db.DateTime, nullable=True)
    accepted_at = db.Column(db.DateTime, nullable=True)
    picked_up_at = db.Column(db.DateTime, nullable=True)
    in_transit_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)
    return_requested_at = db.Column(db.DateTime, nullable=True)
    returned_to_hub_at = db.Column(db.DateTime, nullable=True)

    order = db.relationship("Order", backref=db.backref("deliveries", lazy=True))

    def to_dict(self, include_pin: bool = False) -> dict:
        data = {
            "id": self.id,
            "orderId": self.order_id,
            "riderId": self.rider_id,
            "status": self.status,
            "riderFee": self.rider_fee,
            "pinAttempts": self.pin_attempts,
            "issueNote": self.issue_note,
            "podPhotoPath": self.pod_photo_path,
            "assignedAt": self.assigned_at.isoformat(),
            "expiresAt": self.expires_at.isoformat() if self.expires_at else None,
            "acceptedAt": self.accepted_at.isoformat() if self.accepted_at else None,
            "pickedUpAt": self.picked_up_at.isoformat() if self.picked_up_at else None,
            "inTransitAt": self.in_transit_at.isoformat() if self.in_transit_at else None,
            "deliveredAt": self.delivered_at.isoformat() if self.delivered_at else None,
            "returnRequestedAt": (
                self.return_requested_at.isoformat() if self.return_requested_at else None
            ),
            "returnedToHubAt": (
                self.returned_to_hub_at.isoformat() if self.returned_to_hub_at else None
            ),
            "pickupName": "Shoply Express • Ikeja Dispatch Hub",
            "pickupAddress": "Ikeja Dispatch Hub, Lagos",
            "order": self.order.to_dict() if self.order else None,
        }
        if include_pin:
            data["deliveryPin"] = self.delivery_pin
            data["returnPin"] = self.return_pin
        return data


class RiderTransaction(db.Model):
    __tablename__ = "rider_transactions"

    id = db.Column(db.String(64), primary_key=True)
    rider_id = db.Column(
        db.String(64),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    type = db.Column(
        db.String(24), nullable=False
    )  # earning | bonus | deduction | withdrawal | refund
    amount = db.Column(db.Integer, nullable=False)  # NGN
    balance_after = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(160), nullable=False)
    reference = db.Column(db.String(100), nullable=False, index=True)
    delivery_id = db.Column(
        db.String(64),
        db.ForeignKey("delivery_assignments.id", ondelete="SET NULL"),
        nullable=True,
    )
    status = db.Column(
        db.String(24), default="completed", nullable=False
    )  # completed | processing | failed
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "riderId": self.rider_id,
            "type": self.type,
            "amount": self.amount,
            "balanceAfter": self.balance_after,
            "title": self.title,
            "reference": self.reference,
            "deliveryId": self.delivery_id,
            "status": self.status,
            "createdAt": self.created_at.isoformat(),
        }


class RiderBankAccount(db.Model):
    __tablename__ = "rider_bank_accounts"

    id = db.Column(db.String(64), primary_key=True)
    rider_id = db.Column(
        db.String(64),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bank_code = db.Column(db.String(16), nullable=False)
    bank_name = db.Column(db.String(100), nullable=False)
    account_number = db.Column(db.String(20), nullable=False)
    account_name = db.Column(db.String(160), nullable=False)
    paystack_recipient_code = db.Column(db.String(80), nullable=True)
    is_default = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "riderId": self.rider_id,
            "bankCode": self.bank_code,
            "bankName": self.bank_name,
            "accountNumber": self.account_number,
            "accountName": self.account_name,
            "isDefault": self.is_default,
            "createdAt": self.created_at.isoformat(),
        }


class RiderPayout(db.Model):
    __tablename__ = "rider_payouts"

    id = db.Column(db.String(64), primary_key=True)
    rider_id = db.Column(
        db.String(64),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bank_account_id = db.Column(
        db.String(64),
        db.ForeignKey("rider_bank_accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    amount = db.Column(db.Integer, nullable=False)  # NGN
    fee = db.Column(db.Integer, default=0, nullable=False)
    status = db.Column(
        db.String(24), default="processing", nullable=False
    )  # processing | success | failed | reversed
    idempotency_key = db.Column(db.String(100), unique=True, nullable=False, index=True)
    reference = db.Column(db.String(100), unique=True, nullable=False, index=True)
    paystack_transfer_code = db.Column(db.String(80), nullable=True)
    failure_reason = db.Column(db.Text, nullable=True)
    processed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    bank_account = db.relationship("RiderBankAccount", lazy="joined")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "riderId": self.rider_id,
            "bankAccountId": self.bank_account_id,
            "bankName": self.bank_account.bank_name if self.bank_account else None,
            "accountNumber": self.bank_account.account_number if self.bank_account else None,
            "amount": self.amount,
            "fee": self.fee,
            "status": self.status,
            "reference": self.reference,
            "failureReason": self.failure_reason,
            "processedAt": self.processed_at.isoformat() if self.processed_at else None,
            "createdAt": self.created_at.isoformat(),
        }


class RiderSupportTicket(db.Model):
    __tablename__ = "rider_support_tickets"

    id = db.Column(db.String(64), primary_key=True)
    rider_id = db.Column(
        db.String(64),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    delivery_id = db.Column(db.String(64), nullable=True)
    status = db.Column(db.String(24), default="open", nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "riderId": self.rider_id,
            "subject": self.subject,
            "message": self.message,
            "deliveryId": self.delivery_id,
            "status": self.status,
            "createdAt": self.created_at.isoformat(),
        }

