import hashlib
import hmac
import json
from unittest.mock import patch

import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models import (
    BankChangeOtp,
    DeliveryAddress,
    DeliveryAssignment,
    Order,
    PaymentWebhookEvent,
    RiderBankAccount,
    RiderPayout,
    RiderProfile,
    RiderTransaction,
    User,
)
from app.services.paystack_transfers import calculate_paystack_transfer_fee


@pytest.fixture()
def ctx():
    app = create_app("testing")
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["JWT_SECRET_KEY"] = "test-jwt-secret-key-at-least-32-bytes-long"
    with app.app_context():
        db.create_all()
        rider = User(
            id="rider-fin-1",
            full_name="Test Rider",
            email="rider-fin@shoply.ng",
            phone_number="+2348011112222",
            role="rider",
        )
        rider.set_password("Password123!")
        admin = User(
            id="admin-fin-1",
            full_name="Admin User",
            email="admin-fin@shoply.ng",
            role="admin",
        )
        admin.set_password("Password123!")
        customer = User(
            id="cust-fin-1",
            full_name="Customer User",
            email="cust-fin@shoply.ng",
            role="customer",
        )
        customer.set_password("Password123!")
        profile = RiderProfile(
            id="rp-fin-1",
            user_id=rider.id,
            verification_status="approved",
            is_online=True,
            wallet_balance=60000,
            total_earnings=60000,
        )
        bank = RiderBankAccount(
            id="bnk-fin-1",
            rider_id=rider.id,
            bank_code="058",
            bank_name="GTBank",
            account_number="0123456789",
            account_name="Test Rider",
            paystack_recipient_code="RCP_TEST_123",
            is_default=True,
        )
        opening_tx = RiderTransaction(
            id="rtx-open-1",
            rider_id=rider.id,
            type="earning",
            amount=60000,
            currency="NGN",
            balance_after=60000,
            title="Opening verified earnings",
            reference="OPEN-FIN-1",
            status="completed",
        )
        address = DeliveryAddress(
            id="addr-fin-1",
            user_id=customer.id,
            full_name="Customer User",
            phone_number="+2348033334444",
            street_address="10 Test Road",
            city_or_lga="Ikeja",
            state="Lagos",
        )
        db.session.add_all([rider, admin, customer, profile, bank, opening_tx, address])
        db.session.commit()

        yield {
            "client": app.test_client(),
            "rider_headers": {"Authorization": f"Bearer {create_access_token(identity=rider.id)}"},
            "admin_headers": {"Authorization": f"Bearer {create_access_token(identity=admin.id)}"},
            "cust_headers": {"Authorization": f"Bearer {create_access_token(identity=customer.id)}"},
            "rider_id": rider.id,
            "bank_id": bank.id,
            "address_id": address.id,
            "cust_id": customer.id,
        }
        db.session.remove()
        db.drop_all()


def test_paystack_fee_tiers():
    assert calculate_paystack_transfer_fee(500) == 10
    assert calculate_paystack_transfer_fee(5000) == 10
    assert calculate_paystack_transfer_fee(5001) == 25
    assert calculate_paystack_transfer_fee(50000) == 25
    assert calculate_paystack_transfer_fee(50001) == 50


def test_withdrawal_lifecycle_limits_and_masking(ctx):
    c = ctx["client"]
    rh = ctx["rider_headers"]
    ah = ctx["admin_headers"]

    # Below minimum 500 rejected
    r_min = c.post(
        "/api/rider/withdrawals",
        json={"amount": 400, "bankAccountId": ctx["bank_id"]},
        headers={**rh, "Idempotency-Key": "idk-min"},
    )
    assert r_min.status_code == 400

    # Exceeds daily limit 50,000 rejected
    r_max = c.post(
        "/api/rider/withdrawals",
        json={"amount": 55000, "bankAccountId": ctx["bank_id"]},
        headers={**rh, "Idempotency-Key": "idk-max"},
    )
    assert r_max.status_code == 400

    # Valid withdrawal creates status=requested with fee=10 and masked account number
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 5000, "bankAccountId": ctx["bank_id"]},
        headers={**rh, "Idempotency-Key": "idk-1"},
    )
    assert r_ok.status_code == 201
    payout = r_ok.get_json()["payout"]
    assert payout["status"] == "requested"
    assert payout["fee"] == 10
    assert payout["netAmount"] == 4990
    assert payout["accountNumber"] == "******6789"

    # Duplicate idempotency key returns same payout without double debit
    r_dup = c.post(
        "/api/rider/withdrawals",
        json={"amount": 5000, "bankAccountId": ctx["bank_id"]},
        headers={**rh, "Idempotency-Key": "idk-1"},
    )
    assert r_dup.status_code == 200
    assert r_dup.get_json()["payout"]["id"] == payout["id"]
    assert r_dup.get_json()["walletBalance"] == 55000

    # Wallet breakdown reflects reservedFunds and daily limit
    w = c.get("/api/rider/wallet", headers=rh).get_json()
    assert w["availableBalance"] == 55000
    assert w["reservedFunds"] == 5000
    assert w["dailyWithdrawalLimit"] == 50000
    assert w["remainingDailyLimit"] == 45000

    # Admin approve calls Paystack with net_amount (4990) and moves to processing
    with patch("app.features.admin.routes.initiate_transfer") as mock_transfer:
        mock_transfer.return_value = {"transferCode": "TRF_123", "status": "processing"}
        r_app = c.post(f"/api/admin/rider-payouts/{payout['id']}/approve", headers=ah)
        assert r_app.status_code == 200
        assert r_app.get_json()["payout"]["status"] == "processing"
        assert mock_transfer.call_args.kwargs["amount_ngn"] == 4990

    # Double approve blocked
    r_app2 = c.post(f"/api/admin/rider-payouts/{payout['id']}/approve", headers=ah)
    assert r_app2.status_code == 400


def test_admin_reject_payout_refunds_atomically(ctx):
    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 10000, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-rej-1"},
    )
    pid = r_ok.get_json()["payout"]["id"]
    assert r_ok.get_json()["payout"]["fee"] == 25

    r_rej = c.post(
        f"/api/admin/rider-payouts/{pid}/reject",
        json={"reason": "Suspicious bank change"},
        headers=ctx["admin_headers"],
    )
    assert r_rej.status_code == 200
    assert r_rej.get_json()["payout"]["status"] == "rejected"

    w = c.get("/api/rider/wallet", headers=ctx["rider_headers"]).get_json()
    assert w["availableBalance"] == 60000
    assert w["reservedFunds"] == 0


def test_ambiguous_transfer_timeout_does_not_auto_refund(ctx):
    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 2000, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-timeout"},
    )
    pid = r_ok.get_json()["payout"]["id"]

    with patch("app.features.admin.routes.initiate_transfer", side_effect=RuntimeError("Timeout")):
        r_app = c.post(f"/api/admin/rider-payouts/{pid}/approve", headers=ctx["admin_headers"])
        assert r_app.status_code == 202
        assert r_app.get_json()["payout"]["status"] == "processing"

    w = c.get("/api/rider/wallet", headers=ctx["rider_headers"]).get_json()
    assert w["availableBalance"] == 58000
    assert w["reservedFunds"] == 2000


def test_webhook_signature_and_duplicate_deduplication(ctx, monkeypatch):
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_webhook_secret")
    c = ctx["client"]

    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 3000, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-wh"},
    )
    payout = r_ok.get_json()["payout"]
    with patch("app.features.admin.routes.initiate_transfer") as mock_transfer:
        mock_transfer.return_value = {"transferCode": "TRF_WH", "status": "processing"}
        c.post(f"/api/admin/rider-payouts/{payout['id']}/approve", headers=ctx["admin_headers"])

    payload = json.dumps({
        "event": "transfer.success",
        "data": {"id": 999, "reference": payout["reference"], "status": "success"},
    }).encode("utf-8")

    # Bad signature rejected
    r_bad = c.post(
        "/api/payments/webhook",
        data=payload,
        headers={"Content-Type": "application/json", "x-paystack-signature": "bad"},
    )
    assert r_bad.status_code == 401

    sig = hmac.new(b"sk_test_webhook_secret", payload, hashlib.sha512).hexdigest()
    r1 = c.post(
        "/api/payments/webhook",
        data=payload,
        headers={"Content-Type": "application/json", "x-paystack-signature": sig},
    )
    assert r1.status_code == 200
    assert r1.get_json().get("duplicate") is None

    # Duplicate delivery ignored cleanly
    r2 = c.post(
        "/api/payments/webhook",
        data=payload,
        headers={"Content-Type": "application/json", "x-paystack-signature": sig},
    )
    assert r2.status_code == 200
    assert r2.get_json()["duplicate"] is True
    assert PaymentWebhookEvent.query.count() == 1


def test_cod_disabled_and_reconciliation_healthy(ctx):
    c = ctx["client"]
    r_cod = c.post(
        "/api/orders",
        json={
            "items": [{"productId": "p1", "quantity": 1}],
            "addressId": ctx["address_id"],
            "paymentMethod": "cod",
        },
        headers=ctx["cust_headers"],
    )
    assert r_cod.status_code == 400
    assert "unavailable" in r_cod.get_json()["error"].lower()

    r_rec = c.get("/api/admin/rider-wallet/reconcile", headers=ctx["admin_headers"])
    assert r_rec.status_code == 200
    assert r_rec.get_json()["healthy"] is True


def test_duplicate_earning_blocked_by_db_constraint(ctx):
    order = Order(
        id="SHP-DUP-1",
        user_id=ctx["cust_id"],
        payment_method="card",
        payment_label="Paystack Card",
        payment_status="paid",
        delivery_address_snapshot={"street": "10 Test Road"},
        subtotal=5000,
        delivery_fee=2500,
        total=7500,
    )
    delivery = DeliveryAssignment(
        id="del-dup-1",
        order_id=order.id,
        rider_id=ctx["rider_id"],
        status="delivered",
        delivery_pin="1234",
        rider_fee=1500,
    )
    db.session.add_all([order, delivery])
    db.session.commit()

    db.session.add(
        RiderTransaction(
            id="rtx-earn-1",
            rider_id=ctx["rider_id"],
            type="earning",
            amount=1500,
            currency="NGN",
            balance_after=61500,
            title="Delivery 1",
            reference="REF-EARN-1",
            delivery_id=delivery.id,
            status="completed",
        )
    )
    db.session.commit()

    db.session.add(
        RiderTransaction(
            id="rtx-earn-2",
            rider_id=ctx["rider_id"],
            type="earning",
            amount=1500,
            currency="NGN",
            balance_after=63000,
            title="Delivery 1 Duplicate",
            reference="REF-EARN-2",
            delivery_id=delivery.id,
            status="completed",
        )
    )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_malformed_json_value_error_does_not_auto_refund(ctx):
    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 2500, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-badjson"},
    )
    pid = r_ok.get_json()["payout"]["id"]

    # Previously any ValueError triggered an unsafe auto-refund!
    with patch("app.features.admin.routes.initiate_transfer", side_effect=ValueError("bad json")):
        r_app = c.post(f"/api/admin/rider-payouts/{pid}/approve", headers=ctx["admin_headers"])
        assert r_app.status_code == 202
        assert r_app.get_json()["payout"]["status"] == "processing"

    w = c.get("/api/rider/wallet", headers=ctx["rider_headers"]).get_json()
    assert w["availableBalance"] == 57500
    assert w["reservedFunds"] == 2500


def test_paystack_rejected_refunds_atomically(ctx):
    from app.services.paystack_transfers import PaystackRejected

    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 2500, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-rej-4xx"},
    )
    pid = r_ok.get_json()["payout"]["id"]

    with patch(
        "app.features.admin.routes.initiate_transfer",
        side_effect=PaystackRejected("Invalid recipient"),
    ):
        r_app = c.post(f"/api/admin/rider-payouts/{pid}/approve", headers=ctx["admin_headers"])
        assert r_app.status_code == 400
        assert r_app.get_json()["payout"]["status"] == "failed"

    w = c.get("/api/rider/wallet", headers=ctx["rider_headers"]).get_json()
    assert w["availableBalance"] == 60000
    assert w["reservedFunds"] == 0


def test_success_then_reversed_webhook_refunds_once(ctx, monkeypatch):
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_rev_secret")
    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 4000, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-succ-rev"},
    )
    payout = r_ok.get_json()["payout"]
    with patch("app.features.admin.routes.initiate_transfer") as mock_transfer:
        mock_transfer.return_value = {"transferCode": "TRF_SR", "status": "processing"}
        c.post(f"/api/admin/rider-payouts/{payout['id']}/approve", headers=ctx["admin_headers"])

    def send_wh(ev_name, status):
        body = json.dumps({
            "event": ev_name,
            "data": {"id": 500, "reference": payout["reference"], "status": status},
        }).encode("utf-8")
        sig = hmac.new(b"sk_test_rev_secret", body, hashlib.sha512).hexdigest()
        return c.post(
            "/api/payments/webhook",
            data=body,
            headers={"Content-Type": "application/json", "x-paystack-signature": sig},
        )

    assert send_wh("transfer.success", "success").status_code == 200
    assert c.get("/api/rider/wallet", headers=ctx["rider_headers"]).get_json()["availableBalance"] == 56000

    # Reversal after success MUST refund once
    assert send_wh("transfer.reversed", "reversed").status_code == 200
    assert c.get("/api/rider/wallet", headers=ctx["rider_headers"]).get_json()["availableBalance"] == 60000

    # Duplicate reversal must NOT double-refund
    r_dup = send_wh("transfer.reversed", "reversed")
    assert r_dup.status_code == 200
    assert r_dup.get_json()["duplicate"] is True
    assert c.get("/api/rider/wallet", headers=ctx["rider_headers"]).get_json()["availableBalance"] == 60000


def test_drift_blocks_payout_approval(ctx):
    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 1000, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-drift"},
    )
    pid = r_ok.get_json()["payout"]["id"]

    # Tamper with cached wallet_balance directly to simulate drift
    profile = RiderProfile.query.filter_by(user_id=ctx["rider_id"]).first()
    profile.wallet_balance += 99999
    db.session.commit()

    r_app = c.post(f"/api/admin/rider-payouts/{pid}/approve", headers=ctx["admin_headers"])
    assert r_app.status_code == 409


def test_ignored_webhook_not_saved_as_seen(ctx, monkeypatch):
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_ign_secret")
    c = ctx["client"]
    body = json.dumps({
        "event": "transfer.success",
        "data": {"id": 777, "reference": "WD-MISSING-REF", "status": "success"},
    }).encode("utf-8")
    sig = hmac.new(b"sk_test_ign_secret", body, hashlib.sha512).hexdigest()
    r = c.post(
        "/api/payments/webhook",
        data=body,
        headers={"Content-Type": "application/json", "x-paystack-signature": sig},
    )
    assert r.status_code == 200
    assert r.get_json()["ignored"] is True
    assert PaymentWebhookEvent.query.filter_by(reference="WD-MISSING-REF").count() == 0


def test_late_payment_on_expired_order_flags_needs_refund(ctx, monkeypatch):
    from app.models import AuditLog

    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_late_secret")
    order = Order(
        id="SHP-LATE-1",
        user_id=ctx["cust_id"],
        status="Expired",
        payment_method="card",
        payment_label="Paystack Card",
        payment_status="pending",
        payment_reference="PAY-LATE-1",
        delivery_address_snapshot={"streetAddress": "10 Test Road"},
        subtotal=5000,
        delivery_fee=2500,
        total=7500,
    )
    db.session.add(order)
    db.session.commit()

    body = json.dumps({
        "event": "charge.success",
        "data": {"id": 888, "reference": "PAY-LATE-1", "currency": "NGN", "amount": 750000},
    }).encode("utf-8")
    sig = hmac.new(b"sk_test_late_secret", body, hashlib.sha512).hexdigest()
    r = ctx["client"].post(
        "/api/payments/webhook",
        data=body,
        headers={"Content-Type": "application/json", "x-paystack-signature": sig},
    )
    assert r.status_code == 200
    assert r.get_json()["needsRefund"] is True
    assert db.session.get(Order, "SHP-LATE-1").payment_status == "needs_refund"
    assert PaymentWebhookEvent.query.filter_by(reference="PAY-LATE-1").count() == 1
    assert AuditLog.query.filter_by(action="order.late_payment_needs_refund", target_id="SHP-LATE-1").count() == 1


def test_conflicting_success_after_reversal_logs_alert(ctx, monkeypatch):
    from app.models import AuditLog

    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_conflict_secret")
    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 2000, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-conflict"},
    )
    payout = r_ok.get_json()["payout"]
    with patch("app.features.admin.routes.initiate_transfer") as mock_t:
        mock_t.return_value = {"transferCode": "TRF_CF", "status": "processing"}
        c.post(f"/api/admin/rider-payouts/{payout['id']}/approve", headers=ctx["admin_headers"])

    def send_wh(ev_name, status, ev_id):
        body = json.dumps({
            "event": ev_name,
            "data": {"id": ev_id, "reference": payout["reference"], "status": status},
        }).encode("utf-8")
        sig = hmac.new(b"sk_test_conflict_secret", body, hashlib.sha512).hexdigest()
        return c.post(
            "/api/payments/webhook",
            data=body,
            headers={"Content-Type": "application/json", "x-paystack-signature": sig},
        )

    assert send_wh("transfer.reversed", "reversed", 101).status_code == 200
    r_conf = send_wh("transfer.success", "success", 102)
    assert r_conf.status_code == 200
    assert r_conf.get_json()["conflict"] is True
    assert AuditLog.query.filter_by(action="rider.payout_conflict_double_pay_risk", target_id=payout["id"]).count() == 1

    # Reconciliation must stay healthy after refund (no double-count)
    r_rec = c.get("/api/admin/rider-wallet/reconcile", headers=ctx["admin_headers"])
    assert r_rec.status_code == 200
    assert r_rec.get_json()["healthy"] is True


def test_real_initiate_transfer_response_classification(monkeypatch):
    from unittest.mock import MagicMock
    from app.services.paystack_transfers import PaystackRejected, initiate_transfer

    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_real_helper")

    # Malformed JSON -> RuntimeError (NEVER PaystackRejected)
    bad_json = MagicMock(status_code=200, ok=True, content=b"{not-json")
    bad_json.json.side_effect = ValueError("No JSON")
    with patch("app.services.paystack_transfers.requests.post", return_value=bad_json):
        with pytest.raises(RuntimeError):
            initiate_transfer(amount_ngn=1000, recipient_code="RCP_1", reference="R1", reason="t")

    # 500 error -> RuntimeError
    srv_err = MagicMock(status_code=500, ok=False, content=b'{"status":false,"message":"boom"}')
    srv_err.json.return_value = {"status": False, "message": "boom"}
    with patch("app.services.paystack_transfers.requests.post", return_value=srv_err):
        with pytest.raises(RuntimeError):
            initiate_transfer(amount_ngn=1000, recipient_code="RCP_1", reference="R2", reason="t")

    # 400 duplicate reference -> RuntimeError (might already exist on Paystack)
    dup_err = MagicMock(status_code=400, ok=False, content=b'{"status":false,"message":"Duplicate transfer reference"}')
    dup_err.json.return_value = {"status": False, "message": "Duplicate transfer reference"}
    with patch("app.services.paystack_transfers.requests.post", return_value=dup_err):
        with pytest.raises(RuntimeError):
            initiate_transfer(amount_ngn=1000, recipient_code="RCP_1", reference="R3", reason="t")

    # 400 insufficient balance -> PaystackRejected (definitively never sent)
    rej_err = MagicMock(status_code=400, ok=False, content=b'{"status":false,"message":"Your balance is not enough"}')
    rej_err.json.return_value = {"status": False, "message": "Your balance is not enough"}
    with patch("app.services.paystack_transfers.requests.post", return_value=rej_err):
        with pytest.raises(PaystackRejected):
            initiate_transfer(amount_ngn=1000, recipient_code="RCP_1", reference="R4", reason="t")


def test_sweep_stamps_verified_at_on_failed_verify(ctx):
    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 1500, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-sweep-stamp"},
    )
    pid = r_ok.get_json()["payout"]["id"]
    with patch("app.features.admin.routes.initiate_transfer") as mock_t:
        mock_t.return_value = {"transferCode": "TRF_SW", "status": "processing"}
        c.post(f"/api/admin/rider-payouts/{pid}/approve", headers=ctx["admin_headers"])

    assert db.session.get(RiderPayout, pid).verified_at is None
    with patch("app.features.admin.routes.verify_transfer", return_value=None):
        r_sw = c.post("/api/admin/payments/reconcile-pending", headers=ctx["admin_headers"])
        assert r_sw.status_code == 200
        assert r_sw.get_json()["checkedPayouts"] == 1
    assert db.session.get(RiderPayout, pid).verified_at is not None


def test_verify_payment_does_not_erase_needs_refund(ctx, monkeypatch):
    from unittest.mock import MagicMock
    from app.models import AuditLog

    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_vp_secret")
    o1 = Order(
        id="SHP-VP-REFUND",
        user_id=ctx["cust_id"],
        status="Expired",
        payment_method="card",
        payment_label="Paystack Card",
        payment_status="needs_refund",
        payment_reference="PAY-VP-1",
        delivery_address_snapshot={"streetAddress": "10 Test Road"},
        subtotal=5000,
        delivery_fee=2500,
        total=7500,
    )
    o2 = Order(
        id="SHP-VP-CANCEL",
        user_id=ctx["cust_id"],
        status="Cancelled",
        payment_method="card",
        payment_label="Paystack Card",
        payment_status="pending",
        payment_reference="PAY-VP-2",
        delivery_address_snapshot={"streetAddress": "10 Test Road"},
        subtotal=5000,
        delivery_fee=2500,
        total=7500,
    )
    db.session.add_all([o1, o2])
    db.session.commit()

    # Existing needs_refund MUST NOT be erased
    r1 = ctx["client"].get("/api/payments/verify/PAY-VP-1", headers=ctx["cust_headers"])
    assert r1.status_code == 200
    assert r1.get_json()["verified"] is False
    assert r1.get_json()["needsRefund"] is True
    assert db.session.get(Order, "SHP-VP-REFUND").payment_status == "needs_refund"

    # Cancelled order verified as paid on Paystack MUST become needs_refund, never paid
    ok_resp = MagicMock(ok=True)
    ok_resp.json.return_value = {
        "status": True,
        "data": {"status": "success", "currency": "NGN", "amount": 750000},
    }
    with patch("app.features.payments.routes.requests.get", return_value=ok_resp):
        r2 = ctx["client"].get("/api/payments/verify/PAY-VP-2", headers=ctx["cust_headers"])
        assert r2.status_code == 200
        assert r2.get_json()["verified"] is False
        assert r2.get_json()["needsRefund"] is True
    assert db.session.get(Order, "SHP-VP-CANCEL").payment_status == "needs_refund"
    assert AuditLog.query.filter_by(action="order.late_payment_needs_refund", target_id="SHP-VP-CANCEL").count() == 1


def test_cancel_paid_order_flags_needs_refund(ctx):
    from app.models import AuditLog

    o = Order(
        id="SHP-CANC-PAID",
        user_id=ctx["cust_id"],
        status="Processing",
        payment_method="card",
        payment_label="Paystack Card",
        payment_status="paid",
        payment_reference="PAY-CANC-1",
        delivery_address_snapshot={"streetAddress": "10 Test Road"},
        subtotal=5000,
        delivery_fee=2500,
        total=7500,
    )
    db.session.add(o)
    db.session.commit()

    r = ctx["client"].patch("/api/orders/SHP-CANC-PAID/cancel", headers=ctx["cust_headers"])
    assert r.status_code == 200
    updated = db.session.get(Order, "SHP-CANC-PAID")
    assert updated.status == "Cancelled"
    assert updated.payment_status == "needs_refund"
    assert AuditLog.query.filter_by(action="order.cancelled_paid_needs_refund", target_id="SHP-CANC-PAID").count() == 1


def test_email_change_requires_current_password(ctx):
    c = ctx["client"]
    rh = ctx["rider_headers"]

    # Missing currentPassword -> 403
    r_no_pw = c.patch("/api/auth/me", json={"email": "attacker@evil.com"}, headers=rh)
    assert r_no_pw.status_code == 403
    assert db.session.get(User, ctx["rider_id"]).email == "rider-fin@shoply.ng"

    # Wrong currentPassword -> 403
    r_bad_pw = c.patch(
        "/api/auth/me",
        json={"email": "attacker@evil.com", "currentPassword": "WrongPassword!"},
        headers=rh,
    )
    assert r_bad_pw.status_code == 403
    assert db.session.get(User, ctx["rider_id"]).email == "rider-fin@shoply.ng"

    # Valid currentPassword -> 200
    r_ok = c.patch(
        "/api/auth/me",
        json={"email": "new-rider@shoply.ng", "currentPassword": "Password123!"},
        headers=rh,
    )
    assert r_ok.status_code == 200
    assert db.session.get(User, ctx["rider_id"]).email == "new-rider@shoply.ng"


def test_initialize_payment_blocks_non_pending_and_handles_bad_json(ctx, monkeypatch):
    from unittest.mock import MagicMock

    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_init_secret")
    o_canc = Order(
        id="SHP-INIT-CANC",
        user_id=ctx["cust_id"],
        status="Cancelled",
        payment_method="card",
        payment_label="Paystack Card",
        payment_status="pending",
        payment_reference="PAY-INIT-1",
        delivery_address_snapshot={"streetAddress": "10 Test Road"},
        subtotal=5000,
        delivery_fee=2500,
        total=7500,
    )
    o_ref = Order(
        id="SHP-INIT-REF",
        user_id=ctx["cust_id"],
        status="Processing",
        payment_method="card",
        payment_label="Paystack Card",
        payment_status="needs_refund",
        payment_reference="PAY-INIT-2",
        delivery_address_snapshot={"streetAddress": "10 Test Road"},
        subtotal=5000,
        delivery_fee=2500,
        total=7500,
    )
    o_ok = Order(
        id="SHP-INIT-OK",
        user_id=ctx["cust_id"],
        status="Processing",
        payment_method="card",
        payment_label="Paystack Card",
        payment_status="pending",
        delivery_address_snapshot={"streetAddress": "10 Test Road"},
        subtotal=5000,
        delivery_fee=2500,
        total=7500,
    )
    db.session.add_all([o_canc, o_ref, o_ok])
    db.session.commit()

    r1 = ctx["client"].post(
        "/api/payments/initialize", json={"orderId": "SHP-INIT-CANC"}, headers=ctx["cust_headers"]
    )
    assert r1.status_code == 400
    r2 = ctx["client"].post(
        "/api/payments/initialize", json={"orderId": "SHP-INIT-REF"}, headers=ctx["cust_headers"]
    )
    assert r2.status_code == 400

    bad_json = MagicMock(ok=True)
    bad_json.json.side_effect = ValueError("Malformed JSON")
    with patch("app.features.payments.routes.requests.post", return_value=bad_json):
        r3 = ctx["client"].post(
            "/api/payments/initialize", json={"orderId": "SHP-INIT-OK"}, headers=ctx["cust_headers"]
        )
        assert r3.status_code == 502


def test_delete_bank_blocked_while_payout_active(ctx):
    c = ctx["client"]
    r_ok = c.post(
        "/api/rider/withdrawals",
        json={"amount": 1500, "bankAccountId": ctx["bank_id"]},
        headers={**ctx["rider_headers"], "Idempotency-Key": "idk-del-bank"},
    )
    assert r_ok.status_code == 201

    r_del = c.delete(f"/api/rider/banks/{ctx['bank_id']}", headers=ctx["rider_headers"])
    assert r_del.status_code == 409


def test_bank_otp_fails_closed_in_prod_and_invalidates_old(ctx, monkeypatch):
    c = ctx["client"]
    rh = ctx["rider_headers"]

    # Production without RESEND_API_KEY MUST still require OTP
    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    r_fail = c.post(
        "/api/rider/banks",
        json={
            "bankCode": "058",
            "bankName": "GTBank",
            "accountNumber": "9876543210",
            "accountName": "Test Rider",
        },
        headers=rh,
    )
    assert r_fail.status_code == 400

    # Requesting two OTPs invalidates the first one
    with patch("app.features.rider.routes.send_otp_email"):
        assert c.post("/api/rider/banks/request-otp", json={"action": "add_bank"}, headers=rh).status_code == 200
        assert c.post("/api/rider/banks/request-otp", json={"action": "add_bank"}, headers=rh).status_code == 200
    unused_count = BankChangeOtp.query.filter_by(
        rider_id=ctx["rider_id"], action="add_bank", used_at=None
    ).count()
    assert unused_count == 1
