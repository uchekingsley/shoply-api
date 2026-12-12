from flask import Blueprint, Response, jsonify

docs_bp = Blueprint("docs", __name__)

OPENAPI_SPEC = {
    "openapi": "3.0.3",
    "info": {
        "title": "Shoply Nigeria E-Commerce API",
        "version": "1.0.0",
        "description": (
            "REST API powering Shoply (Nigerian Naira ₦ e-commerce mobile app). "
            "Includes JWT authentication, forgot-password OTP flow, catalog, reviews, "
            "cart & promo validation, orders, Paystack payments, addresses, and wishlist."
        ),
    },
    "servers": [
        {"url": "https://shoply-api-7wre.onrender.com", "description": "Production (Render)"},
        {"url": "http://localhost:5000", "description": "Local Development"},
    ],
    "components": {
        "securitySchemes": {
            "BearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
            }
        }
    },
    "paths": {
        "/": {
            "get": {
                "tags": ["Health"],
                "summary": "Root API status",
                "responses": {"200": {"description": "Service status JSON"}},
            }
        },
        "/api/health": {
            "get": {
                "tags": ["Health"],
                "summary": "Health check",
                "responses": {"200": {"description": "API and DB healthy"}},
            }
        },
        "/api/auth/register": {
            "post": {
                "tags": ["Auth"],
                "summary": "Register a new user account",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["firstName", "lastName", "password"],
                                "properties": {
                                    "firstName": {"type": "string", "example": "Chinedu"},
                                    "lastName": {"type": "string", "example": "Okafor"},
                                    "email": {"type": "string", "example": "chinedu@example.com"},
                                    "phoneNumber": {"type": "string", "example": "+2348012345678"},
                                    "password": {"type": "string", "example": "secret123"},
                                },
                            }
                        }
                    },
                },
                "responses": {"201": {"description": "User created + JWT accessToken"}},
            }
        },
        "/api/auth/login": {
            "post": {
                "tags": ["Auth"],
                "summary": "Sign in with email or Nigerian phone number",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["identifier", "password"],
                                "properties": {
                                    "identifier": {"type": "string", "example": "chinedu@example.com"},
                                    "password": {"type": "string", "example": "secret123"},
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Authenticated user + JWT accessToken"}},
            }
        },
        "/api/auth/me": {
            "get": {
                "tags": ["Auth"],
                "summary": "Get current authenticated user",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Current user profile"}},
            },
            "patch": {
                "tags": ["Auth"],
                "summary": "Update current user profile (firstName, lastName, email, phoneNumber)",
                "security": [{"BearerAuth": []}],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "firstName": {"type": "string"},
                                    "lastName": {"type": "string"},
                                    "email": {"type": "string"},
                                    "phoneNumber": {"type": "string"},
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Updated user profile"}},
            },
        },
        "/api/auth/forgot-password": {
            "post": {
                "tags": ["Auth"],
                "summary": "Request a 6-digit password reset code",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["identifier"],
                                "properties": {"identifier": {"type": "string"}},
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Reset code generated"}},
            }
        },
        "/api/auth/verify-reset-code": {
            "post": {
                "tags": ["Auth"],
                "summary": "Verify a 6-digit password reset code",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["identifier", "code"],
                                "properties": {
                                    "identifier": {"type": "string"},
                                    "code": {"type": "string", "example": "123456"},
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Code is valid"}},
            }
        },
        "/api/auth/reset-password": {
            "post": {
                "tags": ["Auth"],
                "summary": "Reset password using a verified 6-digit code",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["identifier", "code", "newPassword"],
                                "properties": {
                                    "identifier": {"type": "string"},
                                    "code": {"type": "string"},
                                    "newPassword": {"type": "string"},
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Password updated"}},
            }
        },
        "/api/products": {
            "get": {
                "tags": ["Catalog"],
                "summary": "List products with optional category/search filters",
                "responses": {"200": {"description": "Product list"}},
            }
        },
        "/api/products/{product_id}": {
            "get": {
                "tags": ["Catalog"],
                "summary": "Get product details",
                "parameters": [
                    {"name": "product_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "Product details"}},
            }
        },
        "/api/products/{product_id}/similar": {
            "get": {
                "tags": ["Catalog"],
                "summary": "Get similar products",
                "parameters": [
                    {"name": "product_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "Similar products list"}},
            }
        },
        "/api/products/{product_id}/reviews": {
            "get": {
                "tags": ["Reviews"],
                "summary": "List verified product reviews",
                "parameters": [
                    {"name": "product_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "Reviews list"}},
            },
            "post": {
                "tags": ["Reviews"],
                "summary": "Submit a product review",
                "security": [{"BearerAuth": []}],
                "parameters": [
                    {"name": "product_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"201": {"description": "Review created"}},
            },
        },
        "/api/cart": {
            "get": {
                "tags": ["Cart"],
                "summary": "Get authenticated user's cart",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Cart items"}},
            }
        },
        "/api/cart/merge": {
            "post": {
                "tags": ["Cart"],
                "summary": "Merge guest cart items after login",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Merged cart"}},
            }
        },
        "/api/cart/{item_id}": {
            "patch": {
                "tags": ["Cart"],
                "summary": "Update cart item quantity",
                "security": [{"BearerAuth": []}],
                "parameters": [
                    {"name": "item_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "Updated cart item"}},
            },
            "delete": {
                "tags": ["Cart"],
                "summary": "Remove cart item",
                "security": [{"BearerAuth": []}],
                "parameters": [
                    {"name": "item_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "Cart item deleted"}},
            },
        },
        "/api/cart/validate-promo": {
            "post": {
                "tags": ["Cart"],
                "summary": "Validate promo code (SHOPLY10, NAIJA5000, FREESHIP)",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["code", "subtotal"],
                                "properties": {
                                    "code": {"type": "string", "example": "SHOPLY10"},
                                    "subtotal": {"type": "number", "example": 75000},
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Promo discount calculation"}},
            }
        },
        "/api/orders": {
            "get": {
                "tags": ["Orders"],
                "summary": "List user orders",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Orders list"}},
            },
            "post": {
                "tags": ["Orders"],
                "summary": "Create an order",
                "security": [{"BearerAuth": []}],
                "responses": {"201": {"description": "Order created"}},
            },
        },
        "/api/orders/{order_id}/cancel": {
            "patch": {
                "tags": ["Orders"],
                "summary": "Cancel a Processing order",
                "security": [{"BearerAuth": []}],
                "parameters": [
                    {"name": "order_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "Order cancelled"}},
            }
        },
        "/api/addresses": {
            "get": {
                "tags": ["Addresses"],
                "summary": "List saved Nigerian delivery addresses",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Addresses list"}},
            },
            "post": {
                "tags": ["Addresses"],
                "summary": "Add a delivery address",
                "security": [{"BearerAuth": []}],
                "responses": {"201": {"description": "Address created"}},
            },
        },
        "/api/wishlist": {
            "get": {
                "tags": ["Wishlist"],
                "summary": "List wishlist product IDs",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Wishlist items"}},
            }
        },
        "/api/payments/initialize": {
            "post": {
                "tags": ["Payments"],
                "summary": "Initialize Paystack payment",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Paystack authorization URL"}},
            }
        },
        "/api/banners": {
            "get": {
                "tags": ["Catalog"],
                "summary": "List active storefront banners for the mobile app",
                "responses": {"200": {"description": "Array of active banners"}},
            }
        },
        "/api/notifications": {
            "get": {
                "tags": ["Notifications"],
                "summary": "List authenticated user notifications and unread count",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Notifications list + unreadCount"}},
            }
        },
        "/api/admin/analytics": {
            "get": {
                "tags": ["Admin"],
                "summary": "Get revenue, order status breakdown, and low-stock count",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Analytics summary"}, "403": {"description": "Admin required"}},
            }
        },
        "/api/admin/orders": {
            "get": {
                "tags": ["Admin"],
                "summary": "List all customer orders (newest first)",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Orders list"}},
            }
        },
        "/api/admin/orders/{orderId}/status": {
            "patch": {
                "tags": ["Admin"],
                "summary": "Update order fulfillment status and notify customer",
                "security": [{"BearerAuth": []}],
                "parameters": [{"name": "orderId", "in": "path", "required": True, "schema": {"type": "string"}}],
                "responses": {"200": {"description": "Updated order"}},
            }
        },
        "/api/admin/orders/expire-stale": {
            "post": {
                "tags": ["Admin"],
                "summary": "Expire unpaid pending orders older than 30 minutes",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Expired order count"}},
            }
        },
        "/api/admin/products": {
            "post": {
                "tags": ["Admin"],
                "summary": "Create a new catalog product",
                "security": [{"BearerAuth": []}],
                "responses": {"201": {"description": "Created product"}},
            }
        },
        "/api/admin/products/{productId}": {
            "patch": {
                "tags": ["Admin"],
                "summary": "Update product fields",
                "security": [{"BearerAuth": []}],
                "parameters": [{"name": "productId", "in": "path", "required": True, "schema": {"type": "string"}}],
                "responses": {"200": {"description": "Updated product"}},
            },
            "delete": {
                "tags": ["Admin"],
                "summary": "Delete a product",
                "security": [{"BearerAuth": []}],
                "parameters": [{"name": "productId", "in": "path", "required": True, "schema": {"type": "string"}}],
                "responses": {"200": {"description": "Deleted confirmation"}},
            },
        },
        "/api/admin/products/{productId}/stock": {
            "patch": {
                "tags": ["Admin"],
                "summary": "Update variation stock quantity",
                "security": [{"BearerAuth": []}],
                "parameters": [{"name": "productId", "in": "path", "required": True, "schema": {"type": "string"}}],
                "responses": {"200": {"description": "Updated stock"}},
            }
        },
        "/api/admin/categories": {
            "get": {
                "tags": ["Admin"],
                "summary": "List all categories",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Categories list"}},
            },
            "post": {
                "tags": ["Admin"],
                "summary": "Create a new category",
                "security": [{"BearerAuth": []}],
                "responses": {"201": {"description": "Created category"}},
            },
        },
        "/api/admin/customers": {
            "get": {
                "tags": ["Admin"],
                "summary": "List registered customers",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Customers list"}},
            }
        },
        "/api/admin/promos": {
            "get": {
                "tags": ["Admin"],
                "summary": "List all promo codes",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Promo codes list"}},
            },
            "post": {
                "tags": ["Admin"],
                "summary": "Create or update a promo code",
                "security": [{"BearerAuth": []}],
                "responses": {"201": {"description": "Saved promo code"}},
            },
        },
        "/api/admin/banners": {
            "get": {
                "tags": ["Admin"],
                "summary": "List all storefront banners",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Banners list"}},
            },
            "post": {
                "tags": ["Admin"],
                "summary": "Create a new storefront banner",
                "security": [{"BearerAuth": []}],
                "responses": {"201": {"description": "Created banner"}},
            },
        },
        "/api/admin/banners/{bannerId}": {
            "patch": {
                "tags": ["Admin"],
                "summary": "Update or toggle a banner",
                "security": [{"BearerAuth": []}],
                "parameters": [{"name": "bannerId", "in": "path", "required": True, "schema": {"type": "string"}}],
                "responses": {"200": {"description": "Updated banner"}},
            },
            "delete": {
                "tags": ["Admin"],
                "summary": "Delete a banner",
                "security": [{"BearerAuth": []}],
                "parameters": [{"name": "bannerId", "in": "path", "required": True, "schema": {"type": "string"}}],
                "responses": {"200": {"description": "Deleted confirmation"}},
            },
        },
        "/api/admin/staff": {
            "get": {
                "tags": ["Admin"],
                "summary": "List all admin accounts",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Staff list"}},
            },
            "post": {
                "tags": ["Admin"],
                "summary": "Create a new admin account directly",
                "security": [{"BearerAuth": []}],
                "responses": {"201": {"description": "Created admin account"}},
            },
        },
        "/api/admin/uploads/presign": {
            "post": {
                "tags": ["Admin"],
                "summary": "Generate an S3 presigned upload URL",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Presigned uploadUrl and publicUrl"}},
            }
        },
        "/api/admin/audit-logs": {
            "get": {
                "tags": ["Admin"],
                "summary": "List recent sensitive admin audit logs",
                "security": [{"BearerAuth": []}],
                "responses": {"200": {"description": "Audit logs list"}},
            }
        },
    },
}


@docs_bp.get("/openapi.json")
def openapi_json():
    """Serve the OpenAPI 3.0 specification JSON."""
    return jsonify(OPENAPI_SPEC), 200


@docs_bp.get("/docs")
def swagger_ui():
    """Render interactive Swagger UI."""
    html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Shoply API — Swagger Docs</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
  <style>
    body { margin: 0; background: #fafafa; }
    .topbar { background-color: #141414 !important; }
  </style>
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.onload = () => {
      SwaggerUIBundle({
        url: '/api/openapi.json',
        dom_id: '#swagger-ui',
        presets: [SwaggerUIBundle.presets.apis, SwaggerUIBundle.SwaggerUIStandalonePreset],
        layout: 'BaseLayout',
      });
    };
  </script>
</body>
</html>"""
    return Response(html, mimetype="text/html")

