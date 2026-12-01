from flask import Blueprint, jsonify, request
from sqlalchemy import or_

from app.models import Category, Product

catalog_bp = Blueprint("catalog", __name__)


@catalog_bp.get("/categories")
def list_categories():
    """Return all product categories."""
    categories = Category.query.order_by(Category.name.asc()).all()
    return jsonify({"categories": [c.to_dict() for c in categories]}), 200


@catalog_bp.get("/products")
def list_products():
    """Return products with optional category filter, search query, and sorting."""
    category_id = (request.args.get("category") or "").strip()
    query_text = (request.args.get("q") or "").strip()
    sort_by = (request.args.get("sort") or "popular").strip()
    flash_deal = request.args.get("flash_deal")
    best_seller = request.args.get("best_seller")

    q = Product.query

    if category_id:
        q = q.filter(Product.category_id == category_id)

    if query_text:
        pattern = f"%{query_text}%"
        q = q.filter(or_(Product.name.ilike(pattern), Product.description.ilike(pattern)))

    if flash_deal == "true":
        q = q.filter(Product.is_flash_deal.is_(True))

    if best_seller == "true":
        q = q.filter(Product.is_best_seller.is_(True))

    if sort_by == "price_low":
        q = q.order_by(Product.price.asc())
    elif sort_by == "price_high":
        q = q.order_by(Product.price.desc())
    elif sort_by == "rating":
        q = q.order_by(Product.rating.desc())
    else:
        q = q.order_by(Product.is_best_seller.desc(), Product.rating.desc())

    products = q.all()
    return jsonify({"products": [p.to_dict() for p in products]}), 200


@catalog_bp.get("/products/<product_id>")
def get_product(product_id: str):
    """Return a single product and its variations by ID or slug."""
    product = Product.query.filter(
        or_(Product.id == product_id, Product.slug == product_id)
    ).first()
    if not product:
        return jsonify({"error": "Product not found."}), 404

    return jsonify({"product": product.to_dict()}), 200

