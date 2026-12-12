from app.extensions import db


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.String(64), primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    icon_name = db.Column(db.String(64), nullable=True)
    image = db.Column(db.String(500), nullable=True)
    description = db.Column(db.Text, nullable=True)

    products = db.relationship("Product", back_populates="category", lazy="dynamic")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "iconName": self.icon_name,
            "image": self.image,
            "description": self.description,
        }


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.String(64), primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(200), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=False)
    category_id = db.Column(
        db.String(64), db.ForeignKey("categories.id"), nullable=False, index=True
    )
    images = db.Column(db.JSON, default=list, nullable=False)
    price = db.Column(db.Integer, nullable=False)  # NGN (whole Naira)
    original_price = db.Column(db.Integer, nullable=True)
    discount_percentage = db.Column(db.Integer, nullable=True)
    rating = db.Column(db.Float, default=0.0, nullable=False)
    review_count = db.Column(db.Integer, default=0, nullable=False)
    stock_status = db.Column(db.String(32), default="in_stock", nullable=False)
    low_stock_threshold = db.Column(db.Integer, default=5, nullable=True)
    variation_options = db.Column(db.JSON, nullable=True)
    specifications = db.Column(db.JSON, nullable=True)
    delivery_info = db.Column(db.JSON, nullable=True)
    is_flash_deal = db.Column(db.Boolean, default=False, nullable=False)
    is_best_seller = db.Column(db.Boolean, default=False, nullable=False)
    is_recommended = db.Column(db.Boolean, default=False, nullable=False)

    category = db.relationship("Category", back_populates="products")
    variations = db.relationship(
        "ProductVariation", back_populates="product", cascade="all, delete-orphan"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "description": self.description,
            "categoryId": self.category_id,
            "categoryName": self.category.name if self.category else None,
            "images": self.images or [],
            "price": self.price,
            "originalPrice": self.original_price,
            "discountPercentage": self.discount_percentage,
            "rating": self.rating,
            "reviewCount": self.review_count,
            "stockStatus": self.stock_status,
            "lowStockThreshold": self.low_stock_threshold,
            "variationOptions": self.variation_options,
            "variations": [v.to_dict() for v in self.variations],
            "specifications": self.specifications,
            "deliveryInfo": self.delivery_info,
            "isFlashDeal": self.is_flash_deal,
            "isBestSeller": self.is_best_seller,
            "isRecommended": self.is_recommended,
        }


class ProductVariation(db.Model):
    __tablename__ = "product_variations"

    id = db.Column(db.String(64), primary_key=True)
    product_id = db.Column(
        db.String(64), db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    sku = db.Column(db.String(80), unique=True, nullable=False)
    name = db.Column(db.String(160), nullable=False)
    attributes = db.Column(db.JSON, default=dict, nullable=False)
    price = db.Column(db.Integer, nullable=False)
    original_price = db.Column(db.Integer, nullable=True)
    stock = db.Column(db.Integer, default=0, nullable=False)
    is_available = db.Column(db.Boolean, default=True, nullable=False)

    product = db.relationship("Product", back_populates="variations")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "sku": self.sku,
            "name": self.name,
            "attributes": self.attributes or {},
            "price": self.price,
            "originalPrice": self.original_price,
            "stock": self.stock,
            "isAvailable": self.is_available and self.stock > 0,
        }


class Banner(db.Model):
    __tablename__ = "banners"

    id = db.Column(db.String(64), primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    subtitle = db.Column(db.String(255), nullable=True)
    badge = db.Column(db.String(60), nullable=True)
    image_url = db.Column(db.String(500), nullable=False)
    target_route = db.Column(db.String(160), default="products", nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    sort_order = db.Column(db.Integer, default=0, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "subtitle": self.subtitle or "",
            "badge": self.badge,
            "tag": self.badge or "Featured",
            "imageUrl": self.image_url,
            "targetRoute": self.target_route,
            "targetCategory": self.target_route,
            "isActive": self.is_active,
            "sortOrder": self.sort_order,
        }

