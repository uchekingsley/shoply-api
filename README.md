# 🛍️ Shoply API

> Flask REST API backend for **Shoply** — a single-vendor mobile e-commerce application for the Nigerian market (NGN ₦).

Mobile App Repository: **[uchekingsley/shoply](https://github.com/uchekingsley/shoply)**

---

## 🛠️ Tech Stack

- **Framework:** Flask 3.1 (Application Factory + Blueprints)
- **Database / ORM:** SQLAlchemy + Flask-Migrate (SQLite locally, PostgreSQL in production)
- **Auth:** JWT (`Flask-JWT-Extended`) + `werkzeug.security` password hashing
- **CORS:** `Flask-CORS`

---

## 🚀 Getting Started

```bash
# 1. Create and activate virtual environment
python -m venv venv
# Windows:
.\venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Seed the database (7 categories, 14 products, 19 variations, demo user)
python seed.py

# 4. Run the development server
python run.py
```

Server runs at `http://0.0.0.0:5000` (accessible from physical phones on the same Wi-Fi).

---

## 📡 API Endpoints

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | No | Health check |
| `POST` | `/api/auth/register` | No | Register account & issue JWT |
| `POST` | `/api/auth/login` | No | Login with email/phone & password |
| `GET` | `/api/auth/me` | JWT | Current user profile |
| `GET` | `/api/categories` | No | List all categories |
| `GET` | `/api/products` | No | List/search/filter/sort products |
| `GET` | `/api/products/<id>` | No | Product details & variations |
| `GET/POST` | `/api/addresses` | JWT | List or add Nigerian delivery addresses |
| `PATCH` | `/api/addresses/<id>/default` | JWT | Set default delivery address |
| `DELETE` | `/api/addresses/<id>` | JWT | Delete delivery address |
| `GET` | `/api/cart` | JWT | Get persisted cart |
| `POST` | `/api/cart/merge` | JWT | Merge guest cart on login |
| `GET/POST` | `/api/orders` | JWT | List orders or place transactional order |
| `GET` | `/api/orders/<id>` | JWT | Order tracking & receipt |

