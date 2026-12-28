from datetime import datetime, timezone
import hashlib
import hmac
import logging
import os
import time
import uuid
import requests
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models import AuditLog, Order, PaymentWebhookEvent, RiderPayout, RiderProfile, RiderTransaction, User

logger = logging.getLogger(__name__)
payments_bp = Blueprint("payments", __name__)

PAYSTACK_INIT_URL = "https://api.paystack.co/transaction/initialize"
PAYSTACK_VERIFY_URL = "https://api.paystack.co/transaction/verify"


@payments_bp.post("/initialize")
@jwt_required()
@limiter.limit("10 per minute")
def initialize_payment():
    """
    Step 1: Initialize a Paystack transaction for an existing pending Order.
    Never exposes PAYSTACK_SECRET_KEY to the mobile client.
    """
    user_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    order_id = (data.get("orderId") or "").strip()
    callback_url = (data.get("callbackUrl") or "").strip() or None

    if not order_id:
        return jsonify({"error": "orderId is required."}), 400

    order = Order.query.filter_by(id=order_id, user_id=user_id).first()
    if not order:
        return jsonify({"error": "Order not found."}), 404

    if order.payment_method == "cod":
        return jsonify({"error": "Cash on Delivery orders do not use Paystack."}), 400

    if order.payment_status == "paid":
        return jsonify({"error": "This order has already been paid."}), 400
    if order.status != "Processing" or order.payment_status != "pending":
        return jsonify({
            "error": f"Cannot initialize payment for order in status '{order.status}' (payment: '{order.payment_status}')."
        }), 400

    secret_key = os.getenv("PAYSTACK_SECRET_KEY", "").strip()
    if not secret_key:
        return jsonify({"error": "Payment gateway is not configured on server."}), 500

    user = db.session.get(User, user_id)
    email = (user.email if user and user.email else None) or "customer@shoply.ng"
    reference = (
        order.payment_reference
        if order.payment_reference and order.payment_status == "pending"
        else f"{order.id}-{int(time.time())}"
    )

    payload: dict = {
        "email": email,
        "amount": order.total * 100,  # Paystack expects kobo
        "reference": reference,
        "currency": "NGN",
        "metadata": {
            "order_id": order.id,
            "user_id": user_id,
        },
    }
    if callback_url:
        payload["callback_url"] = callback_url

    headers = {
        "Authorization": f"Bearer {secret_key}",
        "Content-Type": "application/json",
    }

    try:
        resp = requests.post(PAYSTACK_INIT_URL, json=payload, headers=headers, timeout=10)
        res_data = resp.json()
    except (requests.RequestException, ValueError):
        return jsonify({"error": "Unable to reach Paystack. Please try again."}), 502

    if not resp.ok or not res_data.get("status"):
        return jsonify({
            "error": res_data.get("message") or "Could not initialize payment."
        }), 400

    order.payment_reference = reference
    db.session.commit()

    return jsonify({
        "authorizationUrl": res_data["data"]["authorization_url"],
        "reference": reference,
        "orderId": order.id,
    }), 200


@payments_bp.get("/verify/<reference>")
@jwt_required()
@limiter.limit("20 per minute")
def verify_payment(reference: str):
    """
    Step 2a: Verify a Paystack transaction server-to-server.
    Checks status == 'success', currency == 'NGN', and exact amount == order.total * 100.
    """
    user_id = get_jwt_identity()
    order = Order.query.filter_by(payment_reference=reference, user_id=user_id).first()
    if not order:
        return jsonify({"error": "Order not found for this payment reference."}), 404

    if order.payment_status == "paid":
        return jsonify({"verified": True, "order": order.to_dict()}), 200
    if order.payment_status == "needs_refund":
        return jsonify({"verified": False, "needsRefund": True, "order": order.to_dict()}), 200

    order_id = order.id
    expected_total = order.total
    snapshot = order.to_dict()
    db.session.commit()  # Release read transaction before external HTTP call

    secret_key = os.getenv("PAYSTACK_SECRET_KEY", "").strip()
    if not secret_key:
        return jsonify({"error": "Payment gateway is not configured on server."}), 500

    headers = {"Authorization": f"Bearer {secret_key}"}
    try:
        resp = requests.get(f"{PAYSTACK_VERIFY_URL}/{reference}", headers=headers, timeout=10)
        res_data = resp.json()
    except (requests.RequestException, ValueError):
        return jsonify({"error": "Unable to verify payment with Paystack."}), 502

    tx = res_data.get("data") or {}
    is_paid = (
        resp.ok
        and res_data.get("status") is True
        and tx.get("status") == "success"
        and tx.get("currency") == "NGN"
        and int(tx.get("amount") or 0) == expected_total * 100
    )

    if not is_paid:
        return jsonify({
            "verified": False,
            "error": "Payment was not completed or amount did not match.",
            "order": snapshot,
        }), 402

    locked_order = (
        db.session.query(Order)
        .filter_by(id=order_id, user_id=user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not locked_order:
        return jsonify({"error": "Order not found for this payment reference."}), 404

    if locked_order.payment_status == "paid":
        db.session.commit()
        return jsonify({"verified": True, "order": locked_order.to_dict()}), 200
    if locked_order.payment_status == "needs_refund":
        db.session.commit()
        return jsonify({"verified": False, "needsRefund": True, "order": locked_order.to_dict()}), 200
    if locked_order.status in ("Cancelled", "Expired") or locked_order.payment_status == "failed":
        locked_order.payment_status = "needs_refund"
        db.session.add(
            AuditLog(
                id=f"aud-{uuid.uuid4().hex[:10]}",
                admin_id="system:paystack_verify",
                action="order.late_payment_needs_refund",
                target_type="order",
                target_id=locked_order.id,
                details={
                    "reference": reference,
                    "orderStatus": locked_order.status,
                    "amount": locked_order.total,
                    "source": "verify_payment",
                },
            )
        )
        db.session.commit()
        return jsonify({
            "verified": False,
            "needsRefund": True,
            "order": locked_order.to_dict(),
        }), 200

    locked_order.payment_status = "paid"
    db.session.commit()
    return jsonify({"verified": True, "order": locked_order.to_dict()}), 200


@payments_bp.post("/webhook")
def paystack_webhook():
    """
    Step 2b: Paystack server-to-server webhook.
    Authenticated via HMAC SHA-512 signature in x-paystack-signature header.
    """
    secret_key = os.getenv("PAYSTACK_SECRET_KEY", "").strip()
    if not secret_key:
        return jsonify({"error": "Webhook secret not configured."}), 500

    signature = request.headers.get("x-paystack-signature", "")
    computed = hmac.new(
        secret_key.encode("utf-8"),
        request.data,
        hashlib.sha512,
    ).hexdigest()

    if not hmac.compare_digest(computed, signature):
        return jsonify({"error": "Invalid signature."}), 401

    event = request.get_json(silent=True) or {}
    event_name = event.get("event") or "unknown"
    tx_data = event.get("data") or {}
    reference = tx_data.get("reference")
    now = datetime.now(timezone.utc)

    event_key = hashlib.sha256(
        f"{event_name}:{reference or ''}:{tx_data.get('status') or ''}:{tx_data.get('id') or ''}".encode(
            "utf-8"
        )
    ).hexdigest()
    webhook_log = PaymentWebhookEvent(
        id=f"whe-{uuid.uuid4().hex[:10]}",
        provider="paystack",
        event_key=event_key,
        event_type=str(event_name)[:64],
        reference=str(reference)[:100] if reference else None,
        status="processed",
        summary={
            "status": tx_data.get("status"),
            "currency": tx_data.get("currency"),
            "amount": tx_data.get("amount"),
            "transferCode": tx_data.get("transfer_code"),
        },
        received_at=now,
    )
    db.session.add(webhook_log)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"received": True, "duplicate": True}), 200

    if event_name == "charge.success":
        order = (
            db.session.query(Order)
            .filter_by(payment_reference=reference)
            .populate_existing()
            .with_for_update()
            .first()
        )
        valid_amount = (
            order
            and tx_data.get("currency") == "NGN"
            and int(tx_data.get("amount") or 0) == order.total * 100
        )
        if valid_amount and order.payment_status == "pending" and order.status not in ("Cancelled", "Expired"):
            order.payment_status = "paid"
            db.session.commit()
            return jsonify({"received": True}), 200
        if valid_amount and (
            order.status in ("Cancelled", "Expired") or order.payment_status == "failed"
        ):
            order.payment_status = "needs_refund"
            db.session.add(
                AuditLog(
                    id=f"aud-{uuid.uuid4().hex[:10]}",
                    admin_id="system:paystack_webhook",
                    action="order.late_payment_needs_refund",
                    target_type="order",
                    target_id=order.id,
                    details={
                        "reference": reference,
                        "orderStatus": order.status,
                        "amount": order.total,
                    },
                )
            )
            logger.warning(
                "Late Paystack charge.success on %s order %s (ref=%s); flagged needs_refund.",
                order.status,
                order.id,
                reference,
            )
            db.session.commit()
            return jsonify({"received": True, "needsRefund": True}), 200
        db.session.rollback()
        return jsonify({"received": True, "ignored": True}), 200
    elif event_name == "transfer.success" and reference:
        payout = (
            db.session.query(RiderPayout)
            .filter_by(reference=reference)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if payout and payout.status == "processing":
            payout.status = "success"
            payout.provider_status = str(tx_data.get("status") or "success")[:40]
            payout.verified_at = now
            payout.processed_at = now
            rtx = RiderTransaction.query.filter_by(
                reference=reference, type="withdrawal"
            ).first()
            if rtx:
                rtx.status = "completed"
            db.session.commit()
            return jsonify({"received": True}), 200
        if payout and payout.status in ("failed", "reversed", "rejected"):
            db.session.add(
                AuditLog(
                    id=f"aud-{uuid.uuid4().hex[:10]}",
                    admin_id="system:paystack_webhook",
                    action="rider.payout_conflict_double_pay_risk",
                    target_type="rider_payout",
                    target_id=payout.id,
                    details={
                        "reference": reference,
                        "localStatus": payout.status,
                        "providerEvent": event_name,
                        "amount": payout.amount,
                    },
                )
            )
            logger.critical(
                "CONFLICT: transfer.success received for already %s payout %s (ref=%s). Possible double pay!",
                payout.status,
                payout.id,
                reference,
            )
            db.session.commit()
            return jsonify({"received": True, "conflict": True}), 200
        db.session.rollback()
        return jsonify({"received": True, "ignored": True}), 200
    elif event_name in ("transfer.failed", "transfer.reversed") and reference:
        payout = (
            db.session.query(RiderPayout)
            .filter_by(reference=reference)
            .populate_existing()
            .with_for_update()
            .first()
        )
        target_status = "reversed" if event_name == "transfer.reversed" else "failed"
        can_transition = payout and (
            payout.status == "processing"
            or (payout.status == "success" and target_status == "reversed")
        )
        if can_transition:
            payout.status = target_status
            payout.provider_status = str(tx_data.get("status") or payout.status)[:40]
            payout.verified_at = now
            payout.processed_at = now
            reason = (
                tx_data.get("reason")
                or tx_data.get("gateway_response")
                or tx_data.get("message")
                or f"Paystack {event_name}"
            )
            payout.failure_reason = str(reason)[:500]
            rtx = RiderTransaction.query.filter_by(
                reference=reference, type="withdrawal"
            ).first()
            if rtx:
                rtx.status = "failed"
            rev_ref = f"REV-{payout.reference}"
            if not RiderTransaction.query.filter_by(reference=rev_ref).first():
                profile = (
                    db.session.query(RiderProfile)
                    .filter_by(user_id=payout.rider_id)
                    .populate_existing()
                    .with_for_update()
                    .first()
                )
                if not profile:
                    db.session.rollback()
                    return jsonify({"error": "Rider profile missing for payout refund."}), 500
                profile.wallet_balance += payout.amount
                db.session.add(
                    RiderTransaction(
                        id=f"rtx-{uuid.uuid4().hex[:10]}",
                        rider_id=payout.rider_id,
                        type="refund",
                        amount=payout.amount,
                        currency="NGN",
                        balance_after=profile.wallet_balance,
                        title=f"Reversed withdrawal {payout.reference}",
                        reference=rev_ref,
                        status="completed",
                    )
                )
            db.session.commit()
            return jsonify({"received": True}), 200
        db.session.rollback()
        return jsonify({"received": True, "ignored": True}), 200

    db.session.rollback()
    return jsonify({"received": True, "ignored": True}), 200
