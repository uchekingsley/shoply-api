import hashlib
import hmac
import os
import time
import requests
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db, limiter
from app.models import Order, User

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
    except requests.RequestException:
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

    secret_key = os.getenv("PAYSTACK_SECRET_KEY", "").strip()
    if not secret_key:
        return jsonify({"error": "Payment gateway is not configured on server."}), 500

    headers = {"Authorization": f"Bearer {secret_key}"}
    try:
        resp = requests.get(f"{PAYSTACK_VERIFY_URL}/{reference}", headers=headers, timeout=10)
        res_data = resp.json()
    except requests.RequestException:
        return jsonify({"error": "Unable to verify payment with Paystack."}), 502

    tx = res_data.get("data") or {}
    is_paid = (
        resp.ok
        and res_data.get("status") is True
        and tx.get("status") == "success"
        and tx.get("currency") == "NGN"
        and int(tx.get("amount") or 0) == order.total * 100
    )

    if not is_paid:
        return jsonify({
            "verified": False,
            "error": "Payment was not completed or amount did not match.",
            "order": order.to_dict(),
        }), 402

    order.payment_status = "paid"
    db.session.commit()
    return jsonify({"verified": True, "order": order.to_dict()}), 200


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
    if event.get("event") == "charge.success":
        tx = event.get("data") or {}
        reference = tx.get("reference")
        order = Order.query.filter_by(payment_reference=reference).first()
        if order and order.payment_status != "paid":
            if (
                tx.get("currency") == "NGN"
                and int(tx.get("amount") or 0) == order.total * 100
            ):
                order.payment_status = "paid"
                db.session.commit()

    return jsonify({"received": True}), 200
