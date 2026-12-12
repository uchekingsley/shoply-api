from app.routes.addresses import addresses_bp
from app.routes.admin import admin_bp
from app.routes.auth import auth_bp
from app.routes.cart import cart_bp
from app.routes.catalog import catalog_bp
from app.routes.docs import docs_bp
from app.routes.health import health_bp
from app.routes.notifications import notifications_bp
from app.routes.orders import orders_bp
from app.routes.payments import payments_bp
from app.routes.rider import rider_bp
from app.routes.wishlist import wishlist_bp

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
