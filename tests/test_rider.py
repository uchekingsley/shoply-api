from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app import create_app
from app.extensions import db
from app.models import DeliveryAssignment, User


@pytest.fixture()
def client():
    app = create_app("development")
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app.test_client()
        db.session.remove()


def _register_user(client, email="cust@shoply.ng", role="customer"):
    res = client.post(
        "/api/auth/register",
        json={
            "firstName": "Amina",
            "lastName": "Bello",
            "email": email,
            "password": "password123",
        },
    )
    assert res.status_code == 201
    if role == "admin":
        user = User.query.filter_by(email=email).first()
        user.role = "admin"
        db.session.commit()
    return res.get_json()["accessToken"], res.get_json()["user"]["id"]


def _register_rider(client, email="rider1@shoply.ng", vehicle_type="motorcycle"):
    res = client.post(
        "/api/rider/register",
        json={
            "firstName": "Tunde",
            "lastName": "Ade",
            "email": email,
            "password": "password123",
            "vehicleType": vehicle_type,
            "plateNumber": "LSD-123AA",
        },
    )
    assert res.status_code == 201
    body = res.get_json()
    return body["accessToken"], body["user"]["id"]


def _create_order_and_assign(client, admin_headers, rider_id, fee=2000, tag="1"):
    cat = client.post(
        "/api/admin/categories", headers=admin_headers, json={"name": f"Phones-{tag}"}
    ).get_json()["category"]
    prod = client.post(
        "/api/admin/products",
        headers=admin_headers,
        json={"name": f"Pixel-{tag}", "categoryId": cat["id"], "price": 15000, "description": "Phone"},
    ).get_json()["product"]
    cust_token, _ = _register_user(client, email=f"buyer-{rider_id}-{tag}@shoply.ng")
    cust_headers = {"Authorization": f"Bearer {cust_token}"}
    addr = client.post(
        "/api/addresses",
        headers=cust_headers,
        json={
            "fullName": "Buyer One",
            "phoneNumber": "08031234567",
            "state": "Lagos",
            "cityOrLGA": "Ikeja",
            "streetAddress": "12 Allen Avenue",
        },
    ).get_json()["address"]
    order = client.post(
        "/api/orders",
        headers=cust_headers,
        json={
            "items": [{"productId": prod["id"], "quantity": 1}],
            "addressId": addr["id"],
            "paymentMethod": "card",
        },
    ).get_json()["order"]
    assign_res = client.post(
        f"/api/admin/orders/{order['id']}/assign-rider",
        headers=admin_headers,
        json={"riderId": rider_id, "riderFee": fee},
    )
    return order, assign_res


def test_rider_rbac_and_registration_validation(client):
    cust_token, _ = _register_user(client, email="notarider@shoply.ng")
    assert (
        client.get("/api/rider/me", headers={"Authorization": f"Bearer {cust_token}"}).status_code
        == 403
    )

    bad_vehicle = client.post(
        "/api/rider/register",
        json={
            "firstName": "Kola",
            "lastName": "Seyi",
            "email": "badveh@shoply.ng",
            "password": "password123",
            "vehicleType": "helicopter",
        },
    )
    assert bad_vehicle.status_code == 400


def test_rider_location_bounds_and_device_token(client):
    rider_token, _ = _register_rider(client, email="gps@shoply.ng")
    headers = {"Authorization": f"Bearer {rider_token}"}

    # Invalid coordinates rejected
    assert client.patch("/api/rider/location", headers=headers, json={"lat": 95, "lng": 3.4}).status_code == 400
    assert client.patch("/api/rider/location", headers=headers, json={"lat": 6.5, "lng": -200}).status_code == 400
    assert client.patch("/api/rider/location", headers=headers, json={"lat": "abc", "lng": 3.4}).status_code == 400

    # Valid coordinates accepted
    ok_gps = client.patch("/api/rider/location", headers=headers, json={"lat": 6.5244, "lng": 3.3792})
    assert ok_gps.status_code == 200
    assert ok_gps.get_json()["riderProfile"]["currentLat"] == 6.5244

    # Push token registration
    assert client.post("/api/rider/device-token", headers=headers, json={"expoPushToken": ""}).status_code == 400
    tok_res = client.post(
        "/api/rider/device-token",
        headers=headers,
        json={"expoPushToken": "ExponentPushToken[test12345]"},
    )
    assert tok_res.status_code == 200


def test_delivery_state_machine_and_cross_rider_isolation(client):
    rider1_token, rider1_id = _register_rider(client, email="r1@shoply.ng")
    rider2_token, rider2_id = _register_rider(client, email="r2@shoply.ng")
    r1_headers = {"Authorization": f"Bearer {rider1_token}"}
    r2_headers = {"Authorization": f"Bearer {rider2_token}"}

    admin_token, _ = _register_user(client, email="admin@shoply.ng", role="admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Approve both riders
    assert client.patch(f"/api/admin/riders/{rider1_id}/verification", headers=admin_headers, json={"status": "approved"}).status_code == 200
    assert client.patch(f"/api/admin/riders/{rider2_id}/verification", headers=admin_headers, json={"status": "approved"}).status_code == 200

    with patch("app.features.admin.routes.send_expo_push") as mock_push:
        client.post(
            "/api/rider/device-token",
            headers=r1_headers,
            json={"expoPushToken": "ExponentPushToken[rider1]"},
        )
        order, assign_res = _create_order_and_assign(client, admin_headers, rider1_id, fee=2500)
        assert assign_res.status_code == 201
        mock_push.assert_called_once()

    delivery = assign_res.get_json()["delivery"]
    delivery_id = delivery["id"]
    pin = delivery["deliveryPin"]

    # Duplicate active assignment rejected with 409
    dup_res = client.post(
        f"/api/admin/orders/{order['id']}/assign-rider",
        headers=admin_headers,
        json={"riderId": rider2_id, "riderFee": 1500},
    )
    assert dup_res.status_code == 409

    # Cross-rider isolation: Rider 2 cannot read or accept Rider 1's assignment
    assert client.get(f"/api/rider/deliveries/{delivery_id}", headers=r2_headers).status_code == 404
    assert client.post(f"/api/rider/deliveries/{delivery_id}/accept", headers=r2_headers).status_code == 404

    # Cannot jump straight from assigned -> picked_up or complete
    assert client.patch(f"/api/rider/deliveries/{delivery_id}/status", headers=r1_headers, json={"status": "picked_up"}).status_code == 400
    assert client.post(f"/api/rider/deliveries/{delivery_id}/complete", headers=r1_headers, json={"pin": pin}).status_code == 400

    # Valid progression: assigned -> accepted -> picked_up -> in_transit -> delivered
    assert client.post(f"/api/rider/deliveries/{delivery_id}/accept", headers=r1_headers).status_code == 200
    assert client.patch(f"/api/rider/deliveries/{delivery_id}/status", headers=r1_headers, json={"status": "picked_up"}).status_code == 200
    # Cannot go backwards picked_up -> picked_up
    assert client.patch(f"/api/rider/deliveries/{delivery_id}/status", headers=r1_headers, json={"status": "picked_up"}).status_code == 400
    assert client.patch(f"/api/rider/deliveries/{delivery_id}/status", headers=r1_headers, json={"status": "in_transit"}).status_code == 200

    comp = client.post(f"/api/rider/deliveries/{delivery_id}/complete", headers=r1_headers, json={"pin": pin})
    assert comp.status_code == 200
    assert comp.get_json()["delivery"]["status"] == "delivered"

    # Cannot re-complete or transition delivered delivery
    assert client.post(f"/api/rider/deliveries/{delivery_id}/complete", headers=r1_headers, json={"pin": pin}).status_code == 400
    assert client.post(f"/api/rider/deliveries/{delivery_id}/issue", headers=r1_headers, json={"note": "Late"}).status_code == 400

    # Earnings credited once
    assert client.get("/api/rider/me", headers=r1_headers).get_json()["riderProfile"]["totalEarnings"] == 2500


def test_pin_lockout_and_expired_offer(client):
    rider_token, rider_id = _register_rider(client, email="pinlock@shoply.ng")
    r_headers = {"Authorization": f"Bearer {rider_token}"}
    admin_token, _ = _register_user(client, email="adminlock@shoply.ng", role="admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    client.patch(f"/api/admin/riders/{rider_id}/verification", headers=admin_headers, json={"status": "approved"})

    _, assign_res = _create_order_and_assign(client, admin_headers, rider_id, fee=1500)
    delivery = assign_res.get_json()["delivery"]
    delivery_id = delivery["id"]
    real_pin = delivery["deliveryPin"]
    wrong_pin = "0000" if real_pin != "0000" else "9999"

    client.post(f"/api/rider/deliveries/{delivery_id}/accept", headers=r_headers)
    client.patch(f"/api/rider/deliveries/{delivery_id}/status", headers=r_headers, json={"status": "in_transit"})

    # 4 wrong PIN attempts return 400; 5th locks with 423 and blocks even real PIN
    for i in range(4):
        resp = client.post(f"/api/rider/deliveries/{delivery_id}/complete", headers=r_headers, json={"pin": wrong_pin})
        assert resp.status_code == 400
    fifth = client.post(f"/api/rider/deliveries/{delivery_id}/complete", headers=r_headers, json={"pin": wrong_pin})
    assert fifth.status_code == 423
    locked_real = client.post(f"/api/rider/deliveries/{delivery_id}/complete", headers=r_headers, json={"pin": real_pin})
    assert locked_real.status_code == 423

    # Expired offer cannot be accepted
    _, assign_res2 = _create_order_and_assign(client, admin_headers, rider_id, fee=1500, tag="2")
    d2_id = assign_res2.get_json()["delivery"]["id"]
    d2 = db.session.get(DeliveryAssignment, d2_id)
    d2.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.session.commit()
    exp_res = client.post(f"/api/rider/deliveries/{d2_id}/accept", headers=r_headers)
    assert exp_res.status_code == 400



def test_supabase_signed_upload_kyc_and_pod(client, monkeypatch):
    rider_token, rider_id = _register_rider(client, email="kycupload@shoply.ng")
    r_headers = {"Authorization": f"Bearer {rider_token}"}
    admin_token, _ = _register_user(client, email="adminkyc@shoply.ng", role="admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Reject unsupported content type and invalid purpose
    assert (
        client.post(
            "/api/rider/uploads/sign",
            headers=r_headers,
            json={"purpose": "kyc", "docType": "nin", "contentType": "application/pdf"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/rider/uploads/sign",
            headers=r_headers,
            json={"purpose": "unknown", "docType": "nin", "contentType": "image/jpeg"},
        ).status_code
        == 400
    )

    monkeypatch.setenv("SUPABASE_URL", "https://demo.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "srv_test_key")

    class _MockResp:
        ok = True
        status_code = 200
        content = b'{}'

        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    with patch("app.services.supabase_storage.requests.post") as mock_post:
        mock_post.return_value = _MockResp(
            {"url": "/object/upload/sign/rider-kyc/path.jpg?token=sig123", "token": "sig123"}
        )
        sign_res = client.post(
            "/api/rider/uploads/sign",
            headers=r_headers,
            json={"purpose": "kyc", "docType": "nin", "contentType": "image/jpeg"},
        )
        assert sign_res.status_code == 200
        signed_data = sign_res.get_json()
        assert signed_data["bucket"] == "rider-kyc"
        assert signed_data["path"].startswith(f"{rider_id}/nin-")

    # Cannot submit another rider's storage path
    bad_kyc = client.patch(
        "/api/rider/kyc",
        headers=r_headers,
        json={"idDocumentPath": "other-user/nin.jpg"},
    )
    assert bad_kyc.status_code == 400

    ok_kyc = client.patch(
        "/api/rider/kyc",
        headers=r_headers,
        json={
            "idDocumentPath": signed_data["path"],
            "driversLicensePath": f"{rider_id}/license-1.png",
            "selfiePath": f"{rider_id}/selfie-1.jpg",
        },
    )
    assert ok_kyc.status_code == 200
    assert ok_kyc.get_json()["riderProfile"]["idDocumentPath"] == signed_data["path"]

    # Reject requires rejectionReason
    assert (
        client.patch(
            f"/api/admin/riders/{rider_id}/verification",
            headers=admin_headers,
            json={"status": "rejected"},
        ).status_code
        == 400
    )
    rej = client.patch(
        f"/api/admin/riders/{rider_id}/verification",
        headers=admin_headers,
        json={"status": "rejected", "rejectionReason": "Blurry ID photo"},
    )
    assert rej.status_code == 200
    assert rej.get_json()["riderProfile"]["rejectionReason"] == "Blurry ID photo"

    # Admin inspects signed KYC document URLs
    with patch("app.services.supabase_storage.requests.post") as mock_sign_read:
        mock_sign_read.return_value = _MockResp({"signedURL": "/object/sign/rider-kyc/x?token=read"})
        docs_res = client.get(f"/api/admin/riders/{rider_id}/documents", headers=admin_headers)
        assert docs_res.status_code == 200
        assert docs_res.get_json()["documents"]["idDocumentUrl"].startswith("https://demo.supabase.co")

    # Approve and complete delivery with Proof of Delivery photo path
    assert (
        client.patch(
            f"/api/admin/riders/{rider_id}/verification",
            headers=admin_headers,
            json={"status": "approved"},
        ).status_code
        == 200
    )
    _, assign_res = _create_order_and_assign(client, admin_headers, rider_id, fee=1500, tag="pod")
    delivery = assign_res.get_json()["delivery"]
    client.post(f"/api/rider/deliveries/{delivery['id']}/accept", headers=r_headers)
    client.patch(
        f"/api/rider/deliveries/{delivery['id']}/status",
        headers=r_headers,
        json={"status": "in_transit"},
    )
    comp = client.post(
        f"/api/rider/deliveries/{delivery['id']}/complete",
        headers=r_headers,
        json={"pin": delivery["deliveryPin"], "podPhotoPath": f"{rider_id}/pod-123.jpg"},
    )
    assert comp.status_code == 200
    assert comp.get_json()["delivery"]["podPhotoPath"] == f"{rider_id}/pod-123.jpg"


def test_wallet_ledger_banks_idempotent_payout_and_webhook(client, monkeypatch):
    import hashlib
    import hmac
    import json

    rider_token, rider_id = _register_rider(client, email="wallet@shoply.ng")
    r_headers = {"Authorization": f"Bearer {rider_token}"}
    admin_token, _ = _register_user(client, email="adminwallet@shoply.ng", role="admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    client.patch(f"/api/admin/riders/{rider_id}/verification", headers=admin_headers, json={"status": "approved"})

    # Complete delivery worth ₦3,000
    _, assign_res = _create_order_and_assign(client, admin_headers, rider_id, fee=3000, tag="wal")
    delivery = assign_res.get_json()["delivery"]
    client.post(f"/api/rider/deliveries/{delivery['id']}/accept", headers=r_headers)
    client.patch(f"/api/rider/deliveries/{delivery['id']}/status", headers=r_headers, json={"status": "in_transit"})
    assert client.post(
        f"/api/rider/deliveries/{delivery['id']}/complete",
        headers=r_headers,
        json={"pin": delivery["deliveryPin"]},
    ).status_code == 200

    # Check wallet ledger
    wal = client.get("/api/rider/wallet", headers=r_headers)
    assert wal.status_code == 200
    wal_json = wal.get_json()
    assert wal_json["walletBalance"] == 3000
    assert wal_json["totalEarnings"] == 3000
    assert len(wal_json["transactions"]) == 1
    assert wal_json["transactions"][0]["type"] == "earning"

    # Banks list & validation
    assert len(client.get("/api/rider/banks/list", headers=r_headers).get_json()["banks"]) > 0
    assert (
        client.post(
            "/api/rider/banks",
            headers=r_headers,
            json={"bankCode": "058", "bankName": "GTBank", "accountNumber": "123", "accountName": "Tunde Ade"},
        ).status_code
        == 400
    )
    bank_res = client.post(
        "/api/rider/banks",
        headers=r_headers,
        json={"bankCode": "058", "bankName": "GTBank", "accountNumber": "0123456789", "accountName": "Tunde Ade"},
    )
    assert bank_res.status_code == 201
    bank_id = bank_res.get_json()["bankAccount"]["id"]

    # Withdrawal validation: missing idempotency key, too small, exceeds balance
    assert client.post("/api/rider/withdrawals", headers=r_headers, json={"amount": 2000, "bankAccountId": bank_id}).status_code == 400
    idem_headers = {**r_headers, "Idempotency-Key": "idem-wd-1"}
    assert client.post("/api/rider/withdrawals", headers=idem_headers, json={"amount": 100, "bankAccountId": bank_id}).status_code == 400
    assert client.post("/api/rider/withdrawals", headers=idem_headers, json={"amount": 9000, "bankAccountId": bank_id}).status_code == 400

    # Valid withdrawal + idempotent replay
    wd1 = client.post("/api/rider/withdrawals", headers=idem_headers, json={"amount": 2000, "bankAccountId": bank_id})
    assert wd1.status_code == 201
    assert wd1.get_json()["walletBalance"] == 1000
    ref = wd1.get_json()["payout"]["reference"]

    wd_replay = client.post("/api/rider/withdrawals", headers=idem_headers, json={"amount": 2000, "bankAccountId": bank_id})
    assert wd_replay.status_code == 200
    assert wd_replay.get_json()["payout"]["reference"] == ref
    assert wd_replay.get_json()["walletBalance"] == 1000

    # Paystack transfer.failed webhook refunds wallet via immutable refund transaction
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_webhook_secret")
    body = json.dumps({"event": "transfer.failed", "data": {"reference": ref}}).encode("utf-8")
    sig = hmac.new(b"sk_test_webhook_secret", body, hashlib.sha512).hexdigest()
    wh = client.post(
        "/api/payments/webhook",
        data=body,
        headers={"x-paystack-signature": sig, "Content-Type": "application/json"},
    )
    assert wh.status_code == 200

    wal_after = client.get("/api/rider/wallet", headers=r_headers).get_json()
    assert wal_after["walletBalance"] == 3000
    assert wal_after["transactions"][0]["type"] == "refund"
    assert wal_after["payouts"][0]["status"] == "failed"


def test_admin_deliveries_reassign_and_payouts(client):
    r1_token, r1_id = _register_rider(client, email="re1@shoply.ng")
    _, r2_id = _register_rider(client, email="re2@shoply.ng")
    r1_headers = {"Authorization": f"Bearer {r1_token}"}

    admin_token, _ = _register_user(client, email="adminre@shoply.ng", role="admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    client.patch(f"/api/admin/riders/{r1_id}/verification", headers=admin_headers, json={"status": "approved"})
    client.patch(f"/api/admin/riders/{r2_id}/verification", headers=admin_headers, json={"status": "approved"})

    _, assign_res = _create_order_and_assign(client, admin_headers, r1_id, fee=1500, tag="re")
    d1_id = assign_res.get_json()["delivery"]["id"]

    # Rider 1 reports issue
    assert (
        client.post(
            f"/api/rider/deliveries/{d1_id}/issue",
            headers=r1_headers,
            json={"note": "Bike puncture"},
        ).status_code
        == 200
    )

    # Admin filters issue_reported deliveries
    issues = client.get("/api/admin/deliveries?status=issue_reported", headers=admin_headers)
    assert issues.status_code == 200
    assert len(issues.get_json()["deliveries"]) == 1
    assert issues.get_json()["deliveries"][0]["issueNote"] == "Bike puncture"

    # Admin reassigns to Rider 2
    re_res = client.post(
        f"/api/admin/deliveries/{d1_id}/reassign",
        headers=admin_headers,
        json={"riderId": r2_id, "riderFee": 1800},
    )
    assert re_res.status_code == 201
    assert re_res.get_json()["delivery"]["riderId"] == r2_id

    payouts_res = client.get("/api/admin/rider-payouts", headers=admin_headers)
    assert payouts_res.status_code == 200
    assert isinstance(payouts_res.get_json()["payouts"], list)


def test_change_password_vehicle_and_support_tickets(client):
    rider_token, _ = _register_rider(client, email="prof@shoply.ng")
    r_headers = {"Authorization": f"Bearer {rider_token}"}

    # Change password validates currentPassword
    assert (
        client.post(
            "/api/auth/change-password",
            headers=r_headers,
            json={"currentPassword": "wrong", "newPassword": "newpass123"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/auth/change-password",
            headers=r_headers,
            json={"currentPassword": "password123", "newPassword": "newpass123"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"identifier": "prof@shoply.ng", "password": "newpass123"},
        ).status_code
        == 200
    )

    # Update vehicle
    veh_bad = client.patch(
        "/api/rider/vehicle",
        headers=r_headers,
        json={"vehicleType": "jet"},
    )
    assert veh_bad.status_code == 400
    veh_ok = client.patch(
        "/api/rider/vehicle",
        headers=r_headers,
        json={"vehicleType": "van", "plateNumber": "abj-999-zz"},
    )
    assert veh_ok.status_code == 200
    assert veh_ok.get_json()["riderProfile"]["vehicleType"] == "van"
    assert veh_ok.get_json()["riderProfile"]["plateNumber"] == "ABJ-999-ZZ"

    # Support ticket persistence
    tkt = client.post(
        "/api/rider/support-tickets",
        headers=r_headers,
        json={"subject": "App crash", "message": "Crash on map route."},
    )
    assert tkt.status_code == 201
    tkts = client.get("/api/rider/support-tickets", headers=r_headers)
    assert tkts.status_code == 200
    assert len(tkts.get_json()["tickets"]) == 1


def test_customer_order_tracking_pin_and_rider_coords(client):
    rider_token, rider_id = _register_rider(client, email="trackrider@shoply.ng")
    r_headers = {"Authorization": f"Bearer {rider_token}"}
    admin_token, _ = _register_user(client, email="admintrack@shoply.ng", role="admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    client.patch(f"/api/admin/riders/{rider_id}/verification", headers=admin_headers, json={"status": "approved"})
    client.patch("/api/rider/location", headers=r_headers, json={"lat": 6.5244, "lng": 3.3792})

    # Create order for customer
    cat = client.post("/api/admin/categories", headers=admin_headers, json={"name": "TrackCat"}).get_json()["category"]
    prod = client.post(
        "/api/admin/products",
        headers=admin_headers,
        json={"name": "Watch", "categoryId": cat["id"], "price": 10000, "description": "Watch"},
    ).get_json()["product"]
    cust_token, _ = _register_user(client, email="trackbuyer@shoply.ng")
    other_token, _ = _register_user(client, email="otherbuyer@shoply.ng")
    cust_headers = {"Authorization": f"Bearer {cust_token}"}
    addr = client.post(
        "/api/addresses",
        headers=cust_headers,
        json={
            "fullName": "Buyer Track",
            "phoneNumber": "08031234567",
            "state": "Lagos",
            "cityOrLGA": "Lekki",
            "streetAddress": "5 Admiralty",
        },
    ).get_json()["address"]
    order = client.post(
        "/api/orders",
        headers=cust_headers,
        json={"items": [{"productId": prod["id"], "quantity": 1}], "addressId": addr["id"], "paymentMethod": "card"},
    ).get_json()["order"]

    # Before assignment
    t0 = client.get(f"/api/orders/{order['id']}/tracking", headers=cust_headers)
    assert t0.status_code == 200
    assert t0.get_json()["delivery"] is None

    # Another user cannot read order tracking
    assert client.get(f"/api/orders/{order['id']}/tracking", headers={"Authorization": f"Bearer {other_token}"}).status_code == 404

    # Assign rider -> customer receives PIN & rider live coords
    assign = client.post(
        f"/api/admin/orders/{order['id']}/assign-rider",
        headers=admin_headers,
        json={"riderId": rider_id, "riderFee": 1500},
    ).get_json()["delivery"]

    t1 = client.get(f"/api/orders/{order['id']}/tracking", headers=cust_headers)
    assert t1.status_code == 200
    body = t1.get_json()
    assert body["delivery"]["deliveryPin"] == assign["deliveryPin"]
    assert body["rider"]["fullName"] == "Tunde Ade"
    assert body["rider"]["currentLat"] == 6.5244
    assert body["rider"]["currentLng"] == 3.3792

    # Once delivered, active PIN is hidden
    client.post(f"/api/rider/deliveries/{assign['id']}/accept", headers=r_headers)
    client.patch(f"/api/rider/deliveries/{assign['id']}/status", headers=r_headers, json={"status": "in_transit"})
    client.post(
        f"/api/rider/deliveries/{assign['id']}/complete",
        headers=r_headers,
        json={"pin": assign["deliveryPin"]},
    )
    t2 = client.get(f"/api/orders/{order['id']}/tracking", headers=cust_headers)
    assert t2.get_json()["delivery"]["deliveryPin"] is None
