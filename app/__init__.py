import os
from dotenv import load_dotenv
from flask import Flask, jsonify
from sqlalchemy import text

from app.config import config_by_name
from app.extensions import cors, db, jwt, limiter, migrate
from app.routes import (
    addresses_bp,
    admin_bp,
    auth_bp,
    cart_bp,
    catalog_bp,
    docs_bp,
    health_bp,
    notifications_bp,
    orders_bp,
    payments_bp,
    wishlist_bp,
)


def create_app(config_name: str | None = None) -> Flask:
    """Application Factory: builds and configures a Flask app instance."""
    load_dotenv()

    env = config_name or os.getenv("FLASK_ENV", "development")
    app = Flask(__name__)
    app.config.from_object(config_by_name.get(env, config_by_name["development"]))

    if env == "production":
        if (
            not os.getenv("SECRET_KEY")
            or app.config["SECRET_KEY"] == "dev-secret-key-change-me"
            or not os.getenv("JWT_SECRET_KEY")
            or app.config["JWT_SECRET_KEY"] == "dev-jwt-secret-change-me"
        ):
            raise RuntimeError(
                "SECRET_KEY and JWT_SECRET_KEY must be set in production."
            )

    # 1. Bind extensions to this app instance
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    cors.init_app(app, resources={r"/api/*": {"origins": "*"}})
    limiter.init_app(app)

    # Import models so SQLAlchemy and Flask-Migrate register all tables
    with app.app_context():
        from app import models  # noqa: F401
        db.create_all()
        # Ensure new payment columns exist on existing PostgreSQL/SQLite orders table
        try:
            db.session.execute(
                text(
                    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_status VARCHAR(32) NOT NULL DEFAULT 'pending'"
                )
            )
            db.session.execute(
                text(
                    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_reference VARCHAR(100)"
                )
            )
            db.session.execute(
                text(
                    "ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(24) NOT NULL DEFAULT 'customer'"
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

    # 2. Register Blueprints under /api
    @app.get("/")
    def root_index():
        return jsonify({
            "service": "Shoply API",
            "status": "ok",
            "health": "/api/health",
            "docs": "/api/docs",
        }), 200

    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(docs_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(addresses_bp, url_prefix="/api/addresses")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")
    app.register_blueprint(catalog_bp, url_prefix="/api")
    app.register_blueprint(cart_bp, url_prefix="/api/cart")
    app.register_blueprint(orders_bp, url_prefix="/api/orders")
    app.register_blueprint(notifications_bp, url_prefix="/api/notifications")
    app.register_blueprint(payments_bp, url_prefix="/api/payments")
    app.register_blueprint(wishlist_bp, url_prefix="/api/wishlist")

    # 3. Clean JWT & Global JSON Error Handlers (PRD Section 11.3)
    @jwt.unauthorized_loader
    def missing_token(_reason):
        return jsonify({"error": "Authentication required. Please sign in."}), 401

    @jwt.invalid_token_loader
    def invalid_token(_reason):
        return jsonify({"error": "Invalid session token. Please sign in again."}), 401

    @jwt.expired_token_loader
    def expired_token(_jwt_header, _jwt_payload):
        return jsonify({"error": "Session expired. Please sign in again."}), 401
    @app.errorhandler(404)
    def not_found(_err):
        return jsonify({"error": "Resource not found"}), 404

    @app.errorhandler(500)
    def internal_error(_err):
        return jsonify({"error": "An unexpected server error occurred"}), 500

    return app

