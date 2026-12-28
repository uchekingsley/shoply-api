import os
from dotenv import load_dotenv
from flask import Flask, jsonify
from sqlalchemy import text
from werkzeug.middleware.proxy_fix import ProxyFix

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
    rider_bp,
    wishlist_bp,
)


def create_app(config_name: str | None = None) -> Flask:
    """Application Factory: builds and configures a Flask app instance."""
    load_dotenv()

    env = config_name or os.getenv("FLASK_ENV", "development")

    sentry_dsn = os.getenv("SENTRY_DSN", "").strip()
    if sentry_dsn and env != "testing":
        try:
            import sentry_sdk
            from sentry_sdk.integrations.flask import FlaskIntegration

            sentry_sdk.init(
                dsn=sentry_dsn,
                integrations=[FlaskIntegration()],
                environment=env,
                traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
                send_default_pii=False,
            )
        except Exception:
            # Never prevent the API from booting if Sentry is unavailable
            pass

    app = Flask(__name__)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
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
    raw_origins = os.getenv(
        "ALLOWED_ORIGINS",
        "https://uchekingsley.github.io,http://localhost:5173,http://localhost:8081,http://localhost:19006",
    )
    allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    cors.init_app(app, resources={r"/api/*": {"origins": allowed_origins}})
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
            db.session.execute(
                text(
                    "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS expo_push_token VARCHAR(200)"
                )
            )
            db.session.execute(
                text(
                    "ALTER TABLE delivery_assignments ADD COLUMN IF NOT EXISTS pin_attempts INTEGER NOT NULL DEFAULT 0"
                )
            )
            db.session.execute(
                text(
                    "ALTER TABLE delivery_assignments ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP"
                )
            )
            db.session.execute(
                text(
                    "ALTER TABLE delivery_assignments ADD COLUMN IF NOT EXISTS picked_up_at TIMESTAMP"
                )
            )
            db.session.execute(
                text(
                    "ALTER TABLE delivery_assignments ADD COLUMN IF NOT EXISTS in_transit_at TIMESTAMP"
                )
            )
            for stmt in (
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS id_document_path VARCHAR(255)",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS drivers_license_path VARCHAR(255)",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS vehicle_insurance_path VARCHAR(255)",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS selfie_path VARCHAR(255)",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS rejection_reason TEXT",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS kyc_submitted_at TIMESTAMP",
                "ALTER TABLE delivery_assignments ADD COLUMN IF NOT EXISTS pod_photo_path VARCHAR(255)",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS wallet_balance INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS city VARCHAR(80)",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS emergency_contact VARCHAR(40)",
                "ALTER TABLE rider_profiles ADD COLUMN IF NOT EXISTS vehicle_model VARCHAR(100)",
                "ALTER TABLE rider_bank_accounts ADD COLUMN IF NOT EXISTS is_default BOOLEAN NOT NULL DEFAULT FALSE",
                "ALTER TABLE rider_payouts ADD COLUMN IF NOT EXISTS failure_reason TEXT",
                "ALTER TABLE rider_payouts ADD COLUMN IF NOT EXISTS processed_at TIMESTAMP",
                "ALTER TABLE delivery_assignments ADD COLUMN IF NOT EXISTS return_pin VARCHAR(8)",
                "ALTER TABLE delivery_assignments ADD COLUMN IF NOT EXISTS return_requested_at TIMESTAMP",
                "ALTER TABLE delivery_assignments ADD COLUMN IF NOT EXISTS returned_to_hub_at TIMESTAMP",
                "ALTER TABLE rider_payouts ADD COLUMN IF NOT EXISTS net_amount INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE rider_payouts ADD COLUMN IF NOT EXISTS provider_status VARCHAR(40)",
                "ALTER TABLE rider_payouts ADD COLUMN IF NOT EXISTS verified_at TIMESTAMP",
                "ALTER TABLE rider_payouts ADD COLUMN IF NOT EXISTS approved_by VARCHAR(64)",
                "ALTER TABLE rider_payouts ADD COLUMN IF NOT EXISTS approved_at TIMESTAMP",
                "ALTER TABLE rider_payouts ADD COLUMN IF NOT EXISTS rejection_reason TEXT",
                "ALTER TABLE rider_transactions ADD COLUMN IF NOT EXISTS currency VARCHAR(3) NOT NULL DEFAULT 'NGN'",
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_rider_transactions_reference ON rider_transactions (reference)",
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_rider_earning_per_delivery ON rider_transactions (delivery_id) WHERE type = 'earning' AND delivery_id IS NOT NULL",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS return_reason VARCHAR(64)",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS return_note TEXT",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS return_photos JSON",
                "ALTER TABLE orders ADD COLUMN IF NOT EXISTS return_requested_at TIMESTAMP",
            ):
                db.session.execute(text(stmt))
            db.session.commit()
        except Exception:
            db.session.rollback()

        try:
            db.session.execute(
                text(
                    "UPDATE orders SET status = 'In Transit', timeline_step = 3 "
                    "WHERE timeline_step < 3 "
                    "AND status NOT IN ('Delivered', 'Cancelled', 'Return Requested') "
                    "AND id IN ("
                    "  SELECT order_id FROM delivery_assignments "
                    "  WHERE status IN ('picked_up', 'in_transit')"
                    ")"
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

        # Bootstrap initial admin if ADMIN_EMAIL & ADMIN_PASSWORD are configured
        admin_email = (os.getenv("ADMIN_EMAIL") or "").strip().lower()
        admin_password = os.getenv("ADMIN_PASSWORD") or ""
        admin_name = (os.getenv("ADMIN_NAME") or "Shoply Admin").strip()
        if admin_email and len(admin_password) >= 6:
            try:
                from app.models import User
                existing = User.query.filter_by(email=admin_email).first()
                if not existing:
                    admin_user = User(
                        id=f"usr-{os.urandom(5).hex()}",
                        full_name=admin_name,
                        email=admin_email,
                        role="admin",
                    )
                    admin_user.set_password(admin_password)
                    db.session.add(admin_user)
                    db.session.commit()
                elif existing.role != "admin":
                    existing.role = "admin"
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
    app.register_blueprint(rider_bp, url_prefix="/api/rider")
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

    @app.errorhandler(405)
    def method_not_allowed(_err):
        return jsonify({"error": "Method not allowed"}), 405

    @app.errorhandler(429)
    def rate_limit_exceeded(_err):
        return jsonify({"error": "Too many requests. Please try again later."}), 429

    @app.errorhandler(500)
    def internal_error(_err):
        return jsonify({"error": "An unexpected server error occurred"}), 500

    @app.cli.command("create-admin")
    def create_admin_cmd():
        """Create or promote an admin user interactively."""
        import click
        from app.models import User

        email = click.prompt("Admin email").strip().lower()
        name = click.prompt("Full name", default="Shoply Admin").strip()
        password = click.prompt("Password (min 6 chars)", hide_input=True)
        if len(password) < 6:
            click.echo("Password must be at least 6 characters.")
            return

        user = User.query.filter_by(email=email).first()
        if user:
            user.role = "admin"
            user.set_password(password)
            click.echo(f"Promoted existing user {email} to admin.")
        else:
            user = User(
                id=f"usr-{os.urandom(5).hex()}",
                full_name=name,
                email=email,
                role="admin",
            )
            user.set_password(password)
            db.session.add(user)
            click.echo(f"Created new admin account: {email}")
        db.session.commit()

    return app

