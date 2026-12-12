import uuid
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import or_

from app.extensions import db
from app.models import Banner, Category, Order, OrderItem, Product, ProductReview, User

catalog_bp = Blueprint("catalog", __name__)


@catalog_bp.get("/banners")
def list_active_banners():
    """Return active storefront banners ordered by sort_order."""
    banners = (
        Banner.query.filter_by(is_active=True)
        .order_by(Banner.sort_order.asc())
        .all()
    )
    return jsonify({"banners": [b.to_dict() for b in banners]}), 200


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

    page = max(1, request.args.get("page", default=1, type=int))
    limit = min(100, max(1, request.args.get("limit", default=20, type=int)))
    paginated = q.paginate(page=page, per_page=limit, error_out=False)

    return jsonify({
        "products": [p.to_dict() for p in paginated.items],
        "pagination": {
            "page": page,
            "limit": limit,
            "total": paginated.total,
            "pages": paginated.pages,
        },
    }), 200


@catalog_bp.get("/products/<product_id>")
def get_product(product_id: str):
    """Return a single product and its variations by ID or slug."""
    product = Product.query.filter(
        or_(Product.id == product_id, Product.slug == product_id)
    ).first()
    if not product:
        return jsonify({"error": "Product not found."}), 404

    return jsonify({"product": product.to_dict()}), 200



@catalog_bp.get("/products/<product_id>/reviews")
def list_product_reviews(product_id: str):
    """List all reviews for a product, newest first."""
    reviews = (
        ProductReview.query.filter_by(product_id=product_id)
        .order_by(ProductReview.created_at.desc())
        .all()
    )
    return jsonify({"reviews": [r.to_dict() for r in reviews]}), 200


@catalog_bp.post("/products/<product_id>/reviews")
@jwt_required()
def create_product_review(product_id: str):
    """
    PRD Rules 8 & 9:
    - Only verified purchasers may review products.
    - Reviews use a 1-5 star rating and written text.
    """
    user_id = get_jwt_identity()
    product = db.session.get(Product, product_id)
    if not product:
        return jsonify({"error": "Product not found."}), 404

    has_purchased = (
        db.session.query(OrderItem.id)
        .join(Order, OrderItem.order_id == Order.id)
        .filter(Order.user_id == user_id, OrderItem.product_id == product_id)
        .first()
    )
    if not has_purchased:
        return jsonify({
            "error": "Only verified purchasers can review this product."
        }), 403

    data = request.get_json(silent=True) or {}
    rating = data.get("rating")
    comment = (data.get("comment") or "").strip()

    if not isinstance(rating, int) or rating < 1 or rating > 5:
        return jsonify({"error": "Rating must be between 1 and 5 stars."}), 400
    if len(comment) < 5:
        return jsonify({"error": "Review comment must be at least 5 characters."}), 400

    user = db.session.get(User, user_id)
    review = ProductReview(
        id=f"rev-{uuid.uuid4().hex[:8]}",
        product_id=product_id,
        user_id=user_id,
        user_name=user.full_name if user else "Shoply Customer",
        rating=rating,
        comment=comment,
        is_verified_purchase=True,
    )
    db.session.add(review)
    db.session.flush()

    all_reviews = ProductReview.query.filter_by(product_id=product_id).all()
    product.review_count = len(all_reviews)
    product.rating = round(sum(r.rating for r in all_reviews) / len(all_reviews), 1)
    db.session.commit()

    return jsonify({"review": review.to_dict()}), 201


PROMO_BANNERS = [
    {
        "id": "banner-1",
        "tag": "Limited Offer",
        "title": "First Purchase Enjoy a Special Offer",
        "subtitle": "Use code SHOPLY10 at checkout",
        "imageUrl": "https://images.unsplash.com/photo-1618366712010-f4ae9c647dcb?w=400&q=80",
        "targetCategory": "cat-electronics",
    },
    {
        "id": "banner-2",
        "tag": "Flash Deal",
        "title": "Up to 25% Off Smartphones & Tech",
        "subtitle": "Same-day dispatch in Lagos & Abuja",
        "imageUrl": "https://images.unsplash.com/photo-1695048133142-1a20484d2569?w=400&q=80",
        "targetCategory": "cat-phones",
    },
    {
        "id": "banner-3",
        "tag": "New Arrivals",
        "title": "Fresh Lagos Streetwear Drops",
        "subtitle": "Heavyweight cotton & Ankara bombers",
        "imageUrl": "https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?w=400&q=80",
        "targetCategory": "cat-fashion",
    },
]


@catalog_bp.get("/banners")
def list_banners():
    """Return promotional banners for the Home curved SVG carousel."""
    return jsonify({"banners": PROMO_BANNERS}), 200


@catalog_bp.get("/products/<product_id>/similar")
def list_similar_products(product_id: str):
    """Return Jumia-style similar product suggestions for the PDP."""
    product = Product.query.filter(
        or_(Product.id == product_id, Product.slug == product_id)
    ).first()
    if not product:
        return jsonify({"error": "Product not found."}), 404

    similar = (
        Product.query.filter(
            Product.category_id == product.category_id,
            Product.id != product.id,
        )
        .limit(6)
        .all()
    )
    if len(similar) < 4:
        extra = (
            Product.query.filter(Product.id != product.id)
            .order_by(Product.rating.desc())
            .limit(6 - len(similar))
            .all()
        )
        seen = {p.id for p in similar}
        for p in extra:
            if p.id not in seen:
                similar.append(p)

    return jsonify({"products": [p.to_dict() for p in similar]}), 200
