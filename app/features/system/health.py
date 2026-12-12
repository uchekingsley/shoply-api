from flask import Blueprint, jsonify

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health_check():
    """Simple endpoint so the React Native app or a monitor can verify the API is live."""
    return jsonify({
        "status": "ok",
        "service": "shoply-api",
        "currency": "NGN",
        "market": "Nigeria",
    }), 200

