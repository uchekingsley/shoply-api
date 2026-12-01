from app import create_app
from app.extensions import db
from app.models import (
    Category,
    DeliveryAddress,
    Order,
    OrderItem,
    Product,
    ProductVariation,
    User,
)


def seed_database() -> None:
    app = create_app()
    with app.app_context():
        db.create_all()

        # 1. Categories (idempotent check)
        if not Category.query.first():
            categories = [
                Category(
                    id="cat-phones",
                    name="Phones & Accessories",
                    slug="phones-accessories",
                    icon_name="phone-portrait-outline",
                    image="https://images.unsplash.com/photo-1598327105666-5b89351aff97?w=300&q=80",
                    description="Smartphones, earbuds, power banks, and chargers",
                ),
                Category(
                    id="cat-fashion",
                    name="Fashion",
                    slug="fashion",
                    icon_name="shirt-outline",
                    image="https://images.unsplash.com/photo-1489987707025-afc232f7ea0f?w=300&q=80",
                    description="Clothing, shoes, watches, and traditional wear",
                ),
                Category(
                    id="cat-electronics",
                    name="Electronics",
                    slug="electronics",
                    icon_name="tv-outline",
                    image="https://images.unsplash.com/photo-1550009158-9ebf69173e03?w=300&q=80",
                    description="Audio, smart TVs, laptops, and accessories",
                ),
                Category(
                    id="cat-home",
                    name="Home & Kitchen",
                    slug="home-kitchen",
                    icon_name="home-outline",
                    image="https://images.unsplash.com/photo-1556911220-e15b29be8c8f?w=300&q=80",
                    description="Blenders, air fryers, and home essentials",
                ),
            ]
            db.session.add_all(categories)

        # 2. Products & Variations
        if not Product.query.first():
            p1 = Product(
                id="prod-1",
                name="iPhone 15 Pro Max",
                slug="iphone-15-pro-max",
                description="Titanium design, A17 Pro chip, and 5x Telephoto camera.",
                category_id="cat-phones",
                images=[
                    "https://images.unsplash.com/photo-1695048133142-1a20484d2569?w=800&q=80"
                ],
                price=1850000,
                original_price=1990000,
                discount_percentage=7,
                rating=4.9,
                review_count=128,
                stock_status="in_stock",
                is_flash_deal=True,
                is_best_seller=True,
                is_recommended=True,
                variation_options=[
                    {"name": "storage", "label": "Storage", "values": ["256GB", "512GB"]}
                ],
                delivery_info={"estimatedDays": "1-2 days in Lagos", "feeNote": "₦2,500 standard"},
            )
            p1.variations = [
                ProductVariation(
                    id="var-1a",
                    sku="IP15PM-256-TI",
                    name="256GB / Natural Titanium",
                    attributes={"storage": "256GB", "color": "Natural Titanium"},
                    price=1850000,
                    original_price=1990000,
                    stock=8,
                    is_available=True,
                ),
                ProductVariation(
                    id="var-1b",
                    sku="IP15PM-512-BLK",
                    name="512GB / Black Titanium",
                    attributes={"storage": "512GB", "color": "Black Titanium"},
                    price=2150000,
                    original_price=2290000,
                    stock=4,
                    is_available=True,
                ),
            ]

            p2 = Product(
                id="prod-2",
                name="Sony WH-1000XM5 Wireless Headphones",
                slug="sony-wh-1000xm5",
                description="Industry-leading noise cancellation with 30-hour battery life.",
                category_id="cat-electronics",
                images=[
                    "https://images.unsplash.com/photo-1618366712010-f4ae9c647dcb?w=800&q=80"
                ],
                price=420000,
                original_price=480000,
                discount_percentage=13,
                rating=4.8,
                review_count=84,
                stock_status="in_stock",
                is_flash_deal=True,
                is_best_seller=True,
                delivery_info={"estimatedDays": "1-3 days", "feeNote": "₦2,500 standard"},
            )
            p2.variations = [
                ProductVariation(
                    id="var-2a",
                    sku="SONY-XM5-BLK",
                    name="Midnight Black",
                    attributes={"color": "Midnight Black"},
                    price=420000,
                    original_price=480000,
                    stock=12,
                    is_available=True,
                )
            ]

            p3 = Product(
                id="prod-3",
                name="Lagos Streetwear Oversized Tee",
                slug="lagos-streetwear-tee",
                description="Heavyweight 260gsm combed cotton tee tailored for comfort.",
                category_id="cat-fashion",
                images=[
                    "https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?w=800&q=80"
                ],
                price=28500,
                original_price=35000,
                discount_percentage=19,
                rating=4.7,
                review_count=46,
                stock_status="in_stock",
                is_best_seller=True,
                is_recommended=True,
            )
            p3.variations = [
                ProductVariation(
                    id="var-3a",
                    sku="LAG-TEE-L-WHT",
                    name="Size L / Off-White",
                    attributes={"size": "L", "color": "Off-White"},
                    price=28500,
                    original_price=35000,
                    stock=15,
                    is_available=True,
                ),
                ProductVariation(
                    id="var-3b",
                    sku="LAG-TEE-XL-CHR",
                    name="Size XL / Charcoal",
                    attributes={"size": "XL", "color": "Charcoal"},
                    price=28500,
                    original_price=35000,
                    stock=9,
                    is_available=True,
                ),
            ]

            p4 = Product(
                id="prod-4",
                name="Digital Smart Air Fryer 6L",
                slug="digital-smart-air-fryer-6l",
                description="Oil-free crispy cooking with 8 preset smart programs.",
                category_id="cat-home",
                images=[
                    "https://images.unsplash.com/photo-1626082927389-6cd097cdc6ec?w=800&q=80"
                ],
                price=115000,
                original_price=140000,
                discount_percentage=18,
                rating=4.6,
                review_count=62,
                stock_status="in_stock",
                is_recommended=True,
            )
            p4.variations = [
                ProductVariation(
                    id="var-4a",
                    sku="AF-6L-BLK",
                    name="6 Litres / Matte Black",
                    attributes={"capacity": "6L"},
                    price=115000,
                    original_price=140000,
                    stock=6,
                    is_available=True,
                )
            ]

            db.session.add_all([p1, p2, p3, p4])

        # 3. Demo User + Nigerian Addresses + Sample Order
        if not User.query.filter_by(email="chinedu@shoply.ng").first():
            demo_user = User(
                id="usr-demo-1",
                full_name="Chinedu Okafor",
                email="chinedu@shoply.ng",
                phone_number="+234 803 123 4567",
            )
            demo_user.set_password("password123")

            addr1 = DeliveryAddress(
                id="addr-1",
                user_id=demo_user.id,
                full_name="Chinedu Okafor",
                phone_number="+234 803 123 4567",
                state="Lagos",
                city_or_lga="Ikeja",
                street_address="14 Allen Avenue",
                landmark="Opposite Oshopey Plaza",
                is_default=True,
            )
            addr2 = DeliveryAddress(
                id="addr-2",
                user_id=demo_user.id,
                full_name="Amina Bello",
                phone_number="+234 812 987 6543",
                state="FCT - Abuja",
                city_or_lga="Maitama",
                street_address="22 Gana Street",
                landmark="Near Transcorp Hilton",
                is_default=False,
            )

            sample_order = Order(
                id="SHP-90421",
                user_id=demo_user.id,
                status="In Transit",
                timeline_step=3,
                payment_method="card",
                payment_label="Paystack Card / USSD",
                delivery_address_snapshot={
                    "id": "addr-1",
                    "fullName": "Chinedu Okafor",
                    "phoneNumber": "+234 803 123 4567",
                    "state": "Lagos",
                    "cityOrLGA": "Ikeja",
                    "streetAddress": "14 Allen Avenue",
                    "landmark": "Opposite Oshopey Plaza",
                    "isDefault": True,
                },
                subtotal=420000,
                discount=0,
                delivery_fee=2500,
                total=422500,
                items=[
                    OrderItem(
                        product_id="prod-2",
                        product_name="Sony WH-1000XM5 Wireless Headphones",
                        variation_name="Midnight Black",
                        quantity=1,
                        unit_price=420000,
                        subtotal=420000,
                    )
                ],
            )

            db.session.add_all([demo_user, addr1, addr2, sample_order])

        # 4. Extra 3 Categories & 10 Products (idempotent by ID)
        extra_categories = [
            Category(
                id="cat-beauty",
                name="Beauty & Grooming",
                slug="beauty-grooming",
                icon_name="sparkles-outline",
                image="https://images.unsplash.com/photo-1596462502278-27bfdc403348?w=300&q=80",
                description="Skincare, fragrances, and grooming kits",
            ),
            Category(
                id="cat-computing",
                name="Computing & Laptops",
                slug="computing-laptops",
                icon_name="laptop-outline",
                image="https://images.unsplash.com/photo-1496181133206-80ce9b88a853?w=300&q=80",
                description="Laptops, monitors, keyboards, and SSDs",
            ),
            Category(
                id="cat-groceries",
                name="Groceries & Pantry",
                slug="groceries-pantry",
                icon_name="basket-outline",
                image="https://images.unsplash.com/photo-1542838132-92c53300491e?w=300&q=80",
                description="Everyday food staples, snacks, and beverages",
            ),
        ]
        for cat in extra_categories:
            if not Category.query.get(cat.id):
                db.session.add(cat)

        extra_products = [
            (
                Product(
                    id="prod-5",
                    name="MacBook Air M3 13-inch",
                    slug="macbook-air-m3-13",
                    description="Supercharged by Apple M3 chip with 18-hour battery life.",
                    category_id="cat-computing",
                    images=["https://images.unsplash.com/photo-1517336714731-489689fd1ca8?w=800&q=80"],
                    price=1750000,
                    original_price=1890000,
                    discount_percentage=7,
                    rating=4.9,
                    review_count=54,
                    stock_status="in_stock",
                    is_best_seller=True,
                ),
                [
                    ProductVariation(id="var-5a", sku="MBA-M3-256-MDN", name="8GB / 256GB Midnight", attributes={"ram": "8GB", "storage": "256GB"}, price=1750000, original_price=1890000, stock=5, is_available=True),
                    ProductVariation(id="var-5b", sku="MBA-M3-512-SLV", name="16GB / 512GB Silver", attributes={"ram": "16GB", "storage": "512GB"}, price=2100000, original_price=2250000, stock=3, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-6",
                    name="Oraimo PowerBox 20000mAh Power Bank",
                    slug="oraimo-powerbox-20000",
                    description="22.5W fast charging dual USB-C power bank built for Naija.",
                    category_id="cat-phones",
                    images=["https://images.unsplash.com/photo-1609091839311-d5365f9ff1c5?w=800&q=80"],
                    price=24500,
                    original_price=30000,
                    discount_percentage=18,
                    rating=4.8,
                    review_count=210,
                    stock_status="in_stock",
                    is_flash_deal=True,
                    is_best_seller=True,
                ),
                [
                    ProductVariation(id="var-6a", sku="ORA-20K-BLK", name="20000mAh / Black", attributes={"color": "Black"}, price=24500, original_price=30000, stock=40, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-7",
                    name="Samsung Galaxy A55 5G",
                    slug="samsung-galaxy-a55-5g",
                    description="6.6-inch Super AMOLED 120Hz display with 50MP OIS camera.",
                    category_id="cat-phones",
                    images=["https://images.unsplash.com/photo-1610945415295-d9bbf067e59c?w=800&q=80"],
                    price=540000,
                    original_price=590000,
                    discount_percentage=8,
                    rating=4.7,
                    review_count=73,
                    stock_status="in_stock",
                    is_recommended=True,
                ),
                [
                    ProductVariation(id="var-7a", sku="SAM-A55-128-NVY", name="128GB / Awesome Navy", attributes={"storage": "128GB", "color": "Navy"}, price=540000, original_price=590000, stock=10, is_available=True),
                    ProductVariation(id="var-7b", sku="SAM-A55-256-ICE", name="256GB / Ice Blue", attributes={"storage": "256GB", "color": "Ice Blue"}, price=610000, original_price=660000, stock=6, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-8",
                    name="Keychron K2 Mechanical Keyboard",
                    slug="keychron-k2-mechanical-keyboard",
                    description="Wireless hot-swappable RGB mechanical keyboard for Mac & Windows.",
                    category_id="cat-computing",
                    images=["https://images.unsplash.com/photo-1595225476474-87563907a212?w=800&q=80"],
                    price=135000,
                    original_price=155000,
                    discount_percentage=13,
                    rating=4.8,
                    review_count=39,
                    stock_status="in_stock",
                ),
                [
                    ProductVariation(id="var-8a", sku="KEY-K2-BRN", name="Gateron Brown / Aluminum", attributes={"switch": "Brown"}, price=135000, original_price=155000, stock=7, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-9",
                    name="CeraVe Foaming Facial Cleanser 473ml",
                    slug="cerave-foaming-cleanser-473ml",
                    description="Gentle daily cleanser with ceramides and niacinamide for normal to oily skin.",
                    category_id="cat-beauty",
                    images=["https://images.unsplash.com/photo-1556228720-195a672e8a03?w=800&q=80"],
                    price=22000,
                    original_price=26000,
                    discount_percentage=15,
                    rating=4.9,
                    review_count=165,
                    stock_status="in_stock",
                    is_best_seller=True,
                ),
                [
                    ProductVariation(id="var-9a", sku="CRV-CLN-473", name="473ml Bottle", attributes={"size": "473ml"}, price=22000, original_price=26000, stock=25, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-10",
                    name="Lattafa Khamrah Eau de Parfum 100ml",
                    slug="lattafa-khamrah-edp-100ml",
                    description="Warm spicy-sweet unisex fragrance with long-lasting projection.",
                    category_id="cat-beauty",
                    images=["https://images.unsplash.com/photo-1541643600914-78b084683601?w=800&q=80"],
                    price=48000,
                    original_price=58000,
                    discount_percentage=17,
                    rating=4.8,
                    review_count=92,
                    stock_status="in_stock",
                    is_flash_deal=True,
                ),
                [
                    ProductVariation(id="var-10a", sku="LAT-KHM-100", name="100ml EDP", attributes={"volume": "100ml"}, price=48000, original_price=58000, stock=14, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-11",
                    name="Classic Ankara Bomber Jacket",
                    slug="classic-ankara-bomber-jacket",
                    description="Modern tailored bomber jacket crafted with vibrant wax-print fabric.",
                    category_id="cat-fashion",
                    images=["https://images.unsplash.com/photo-1551028719-00167b16eac5?w=800&q=80"],
                    price=45000,
                    original_price=55000,
                    discount_percentage=18,
                    rating=4.7,
                    review_count=31,
                    stock_status="in_stock",
                    is_recommended=True,
                ),
                [
                    ProductVariation(id="var-11a", sku="ANK-BMB-M", name="Size M", attributes={"size": "M"}, price=45000, original_price=55000, stock=8, is_available=True),
                    ProductVariation(id="var-11b", sku="ANK-BMB-L", name="Size L", attributes={"size": "L"}, price=45000, original_price=55000, stock=10, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-12",
                    name="LG 43-inch 4K UHD Smart TV",
                    slug="lg-43-4k-uhd-smart-tv",
                    description="Crisp 4K HDR10 display with WebOS smart streaming apps built in.",
                    category_id="cat-electronics",
                    images=["https://images.unsplash.com/photo-1593359677879-a4bb92f829d1?w=800&q=80"],
                    price=385000,
                    original_price=430000,
                    discount_percentage=10,
                    rating=4.6,
                    review_count=47,
                    stock_status="in_stock",
                ),
                [
                    ProductVariation(id="var-12a", sku="LG-43-4K-BLK", name="43-inch / Standard", attributes={"size": "43-inch"}, price=385000, original_price=430000, stock=4, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-13",
                    name="Binatone Heavy-Duty Blender 1.5L",
                    slug="binatone-blender-1-5l",
                    description="Unbreakable jug 600W motor ideal for smoothies, pepper, and nuts.",
                    category_id="cat-home",
                    images=["https://images.unsplash.com/photo-1570222094114-d054a817e56b?w=800&q=80"],
                    price=52000,
                    original_price=60000,
                    discount_percentage=13,
                    rating=4.7,
                    review_count=118,
                    stock_status="in_stock",
                    is_best_seller=True,
                ),
                [
                    ProductVariation(id="var-13a", sku="BIN-BLD-15L", name="1.5L + Mill", attributes={"capacity": "1.5L"}, price=52000, original_price=60000, stock=18, is_available=True),
                ],
            ),
            (
                Product(
                    id="prod-14",
                    name="Mama Gold Parboiled Rice 50kg",
                    slug="mama-gold-rice-50kg",
                    description="Stone-free premium long-grain Nigerian parboiled rice.",
                    category_id="cat-groceries",
                    images=["https://images.unsplash.com/photo-1586201375761-83865001e31c?w=800&q=80"],
                    price=88000,
                    original_price=95000,
                    discount_percentage=7,
                    rating=4.8,
                    review_count=142,
                    stock_status="in_stock",
                    is_flash_deal=True,
                ),
                [
                    ProductVariation(id="var-14a", sku="MGLD-50KG", name="50kg Bag", attributes={"weight": "50kg"}, price=88000, original_price=95000, stock=22, is_available=True),
                ],
            ),
        ]

        for prod, vars_list in extra_products:
            if not Product.query.get(prod.id):
                prod.variations = vars_list
                db.session.add(prod)

        db.session.commit()
        print("Seeded Shoply database successfully!")


if __name__ == "__main__":
    seed_database()

