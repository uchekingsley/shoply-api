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
