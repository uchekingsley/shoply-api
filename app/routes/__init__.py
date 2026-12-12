from app.features.addresses.routes import addresses_bp
from app.features.admin.routes import admin_bp
from app.features.auth.routes import auth_bp
from app.features.cart.routes import cart_bp
from app.features.catalog.routes import catalog_bp
from app.features.notifications.routes import notifications_bp
from app.features.orders.routes import orders_bp
from app.features.payments.routes import payments_bp
from app.features.rider.routes import rider_bp
from app.features.system.docs import docs_bp
from app.features.system.health import health_bp
from app.features.wishlist.routes import wishlist_bp

__all__ = [
    "health_bp",
    "auth_bp",
    "addresses_bp",
    "admin_bp",
    "catalog_bp",
    "docs_bp",
    "cart_bp",
    "orders_bp",
    "notifications_bp",
    "payments_bp",
    "rider_bp",
    "wishlist_bp",
]
