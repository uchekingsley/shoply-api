import pytest
from app import create_app
from app.extensions import db
from app.models import User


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


def _register_and_token(client, email="test@shoply.ng", role="customer"):
    res = client.post(
        "/api/auth/register",
        json={
            "firstName": "Chinedu",
            "lastName": "Okafor",
            "email": email,
            "password": "password123",
        },
    )
    assert res.status_code == 201
    if role == "admin":
        user = User.query.filter_by(email=email).first()
        user.role = "admin"
        db.session.commit()
    return res.get_json()["accessToken"]


def test_health_and_root(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/health").status_code == 200


def test_forgot_password_never_exposes_demo_code(client):
    _register_and_token(client, email="otp@shoply.ng")
    res = client.post("/api/auth/forgot-password", json={"identifier": "otp@shoply.ng"})
    assert res.status_code == 200
    body = res.get_json()
    assert "demoCode" not in body


def test_promo_validation_from_db(client):
    res = client.post("/api/cart/validate-promo", json={"code": "SHOPLY10", "subtotal": 20000})
    assert res.status_code == 200
    assert res.get_json()["discountAmount"] == 2000.0

    bad = client.post("/api/cart/validate-promo", json={"code": "INVALID99", "subtotal": 20000})
    assert bad.status_code == 400


def test_admin_permissions_and_notifications(client):
    cust_token = _register_and_token(client, email="cust@shoply.ng", role="customer")
    res_forbidden = client.get(
        "/api/admin/analytics",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert res_forbidden.status_code == 403

    admin_token = _register_and_token(client, email="admin@shoply.ng", role="admin")
    res_ok = client.get(
        "/api/admin/analytics",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_ok.status_code == 200

    notif_res = client.get(
        "/api/notifications",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert notif_res.status_code == 200
    assert notif_res.get_json()["unreadCount"] == 0


def test_admin_banners_and_staff_flow(client):
    admin_token = _register_and_token(client, email="owner@shoply.ng", role="admin")
    headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Create a banner and verify public /api/banners returns it
    ban_res = client.post(
        "/api/admin/banners",
        headers=headers,
        json={
            "title": "Lagos Flash Sale",
            "subtitle": "Up to 25% off",
            "badge": "FLASH",
            "imageUrl": "https://example.com/banner.jpg",
            "targetRoute": "/products",
        },
    )
    assert ban_res.status_code == 201
    banner_id = ban_res.get_json()["banner"]["id"]

    pub_banners = client.get("/api/banners")
    assert pub_banners.status_code == 200
    assert len(pub_banners.get_json()["banners"]) == 1

    # Pause banner -> no longer in public active list
    patch_res = client.patch(
        f"/api/admin/banners/{banner_id}",
        headers=headers,
        json={"isActive": False},
    )
    assert patch_res.status_code == 200
    assert len(client.get("/api/banners").get_json()["banners"]) == 0

    # Delete banner
    del_res = client.delete(f"/api/admin/banners/{banner_id}", headers=headers)
    assert del_res.status_code == 200

    # 2. Create a staff admin directly and log in with it
    staff_res = client.post(
        "/api/admin/staff",
        headers=headers,
        json={
            "firstName": "Ops",
            "lastName": "Manager",
            "email": "ops@shoply.ng",
            "password": "strongpassword",
        },
    )
    assert staff_res.status_code == 201
    assert staff_res.get_json()["admin"]["role"] == "admin"

    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "ops@shoply.ng", "password": "strongpassword"},
    )
    assert login_res.status_code == 200
    assert login_res.get_json()["user"]["role"] == "admin"


def test_invalid_login_and_upload_validation(client):
    _register_and_token(client, email="buyer@shoply.ng", role="customer")
    bad_login = client.post(
        "/api/auth/login",
        json={"identifier": "buyer@shoply.ng", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    admin_token = _register_and_token(client, email="secadmin@shoply.ng", role="admin")
    bad_upload = client.post(
        "/api/admin/uploads/presign",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"filename": "payload.exe", "contentType": "application/x-msdownload"},
    )
    assert bad_upload.status_code == 400


def test_catalog_cart_and_server_side_order_pricing(client):
    admin_token = _register_and_token(client, email="catadmin@shoply.ng", role="admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    cat_res = client.post(
        "/api/admin/categories",
        headers=admin_headers,
        json={"name": "Electronics"},
    )
    assert cat_res.status_code == 201
    cat_id = cat_res.get_json()["category"]["id"]

    prod_res = client.post(
        "/api/admin/products",
        headers=admin_headers,
        json={
            "name": "PowerBank 20000mAh",
            "categoryId": cat_id,
            "price": 15000,
            "description": "Fast charging power bank",
        },
    )
    assert prod_res.status_code == 201
    product_id = prod_res.get_json()["product"]["id"]

    # Public product retrieval
    list_res = client.get("/api/products")
    assert list_res.status_code == 200
    assert len(list_res.get_json()["products"]) == 1

    # Customer cart + address + order (attempting fake price injection)
    cust_token = _register_and_token(client, email="shopper@shoply.ng", role="customer")
    cust_headers = {"Authorization": f"Bearer {cust_token}"}

    cart_res = client.post(
        "/api/cart/merge",
        headers=cust_headers,
        json={"items": [{"productId": product_id, "quantity": 2}]},
    )
    assert cart_res.status_code == 200
    assert len(cart_res.get_json()["items"]) == 1

    addr_res = client.post(
        "/api/addresses",
        headers=cust_headers,
        json={
            "fullName": "Chinedu Okafor",
            "phoneNumber": "08031234567",
            "state": "Lagos",
            "cityOrLGA": "Ikeja",
            "streetAddress": "12 Allen Avenue",
        },
    )
    assert addr_res.status_code == 201
    address_id = addr_res.get_json()["address"]["id"]

    order_res = client.post(
        "/api/orders",
        headers=cust_headers,
        json={
            "items": [{"productId": product_id, "quantity": 2}],
            "addressId": address_id,
            "paymentMethod": "card",
            "total": 100,  # Tampered client total must be ignored by server
        },
    )
    assert order_res.status_code == 201
    order = order_res.get_json()["order"]
    assert order["subtotal"] == 30000
    assert order["total"] >= 30000

    # Verify admin audit log recorded product creation
    logs_res = client.get("/api/admin/audit-logs", headers=admin_headers)
    assert logs_res.status_code == 200
    assert any(log["action"] == "product.created" for log in logs_res.get_json()["auditLogs"])


def test_rider_registration_dispatch_and_pin_completion(client):
    # 1. Register rider (pending)
    rid_res = client.post(
        "/api/rider/register",
        json={
            "firstName": "Tunde",
            "lastName": "Adebayo",
            "email": "tunde.rider@shoply.ng",
            "password": "password123",
            "vehicleType": "motorcycle",
            "plateNumber": "LAG-402-XY",
        },
    )
    assert rid_res.status_code == 201
    rider_id = rid_res.get_json()["user"]["id"]
    rider_headers = {"Authorization": f"Bearer {rid_res.get_json()['accessToken']}"}

    # Unapproved rider cannot go online
    assert (
        client.patch(
            "/api/rider/availability",
            headers=rider_headers,
            json={"isOnline": True},
        ).status_code
        == 403
    )

    # 2. Admin approves rider
    admin_token = _register_and_token(client, email="dispatch@shoply.ng", role="admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    assert (
        client.patch(
            f"/api/admin/riders/{rider_id}/verification",
            headers=admin_headers,
            json={"status": "approved"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/rider/availability",
            headers=rider_headers,
            json={"isOnline": True},
        ).status_code
        == 200
    )

    # 3. Create order & assign rider
    cat = client.post("/api/admin/categories", headers=admin_headers, json={"name": "Tech"}).get_json()["category"]
    prod = client.post(
        "/api/admin/products",
        headers=admin_headers,
        json={"name": "Earbuds", "categoryId": cat["id"], "price": 10000, "description": "ANC"},
    ).get_json()["product"]
    cust_headers = {"Authorization": f"Bearer {_register_and_token(client, email='custpin@shoply.ng')}"}
    addr = client.post(
        "/api/addresses",
        headers=cust_headers,
        json={
            "fullName": "Customer One",
            "phoneNumber": "08031234567",
            "state": "Lagos",
            "cityOrLGA": "Yaba",
            "streetAddress": "10 Herbert Macaulay",
        },
    ).get_json()["address"]
    order = client.post(
        "/api/orders",
        headers=cust_headers,
        json={"items": [{"productId": prod["id"], "quantity": 1}], "addressId": addr["id"], "paymentMethod": "card"},
    ).get_json()["order"]

    assign_res = client.post(
        f"/api/admin/orders/{order['id']}/assign-rider",
        headers=admin_headers,
        json={"riderId": rider_id, "riderFee": 2000},
    )
    assert assign_res.status_code == 201
    delivery = assign_res.get_json()["delivery"]
    pin = delivery["deliveryPin"]

    # 4. Rider accepts, transitions to in_transit, fails wrong PIN, completes with real PIN
    assert client.post(f"/api/rider/deliveries/{delivery['id']}/accept", headers=rider_headers).status_code == 200
    assert (
        client.patch(
            f"/api/rider/deliveries/{delivery['id']}/status",
            headers=rider_headers,
            json={"status": "in_transit"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/rider/deliveries/{delivery['id']}/complete",
            headers=rider_headers,
            json={"pin": "0000" if pin != "0000" else "9999"},
        ).status_code
        == 400
    )
    comp_res = client.post(
        f"/api/rider/deliveries/{delivery['id']}/complete",
        headers=rider_headers,
        json={"pin": pin},
    )
    assert comp_res.status_code == 200
    assert comp_res.get_json()["delivery"]["status"] == "delivered"

    me_res = client.get("/api/rider/me", headers=rider_headers)
    assert me_res.get_json()["riderProfile"]["totalEarnings"] == 2000

