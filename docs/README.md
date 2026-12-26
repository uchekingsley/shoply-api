# Shoply Documentation

Central documentation for the **Shoply** Nigerian e-commerce backend (`shoply-api`) and how it connects the four repositories in the Shoply ecosystem.

## Documentation Index

| Document | Description |
| :--- | :--- |
| [ECOSYSTEM.md](./ECOSYSTEM.md) | System architecture, Mermaid diagrams, 4-digit delivery PIN flow, local client connection setup, shared order statuses, interstate/park dispatch status, and shared validation rules. |
| [API_REFERENCE.md](./API_REFERENCE.md) | Accurate endpoint reference derived from the Flask blueprints under `app/features/`, including auth requirements, request/response fields, and error status codes. |
| [DEPLOYMENT_AND_RUNBOOK.md](./DEPLOYMENT_AND_RUNBOOK.md) | Local development setup, environment variables, Render deployment and CORS configuration, `create-admin` CLI command, and operational troubleshooting. |

### Interactive API Docs (Live)

- **Swagger UI:** `https://shoply-api-7wre.onrender.com/api/docs`
- **OpenAPI 3.0.3 Spec:** `https://shoply-api-7wre.onrender.com/api/openapi.json`
- **Health Check:** `https://shoply-api-7wre.onrender.com/api/health`

## Shoply Ecosystem Repositories

| Repository | Stack | Role | Live URL |
| :--- | :--- | :--- | :--- |
| [uchekingsley/shoply](https://github.com/uchekingsley/shoply) | React Native / Expo | Customer mobile app (browse, cart, Paystack checkout, tracking, returns) | Mobile app |
| [uchekingsley/shoply-rider](https://github.com/uchekingsley/shoply-rider) | React Native / Expo | Rider mobile app (KYC, availability, live GPS, PIN delivery completion, wallet & payouts) | Mobile app |
| [uchekingsley/shoply-admin](https://github.com/uchekingsley/shoply-admin) | React / Vite | Web admin dashboard (orders, catalog, banners, promos, rider KYC, dispatch, payouts) | https://uchekingsley.github.io/shoply-admin/ |
| [uchekingsley/shoply-api](https://github.com/uchekingsley/shoply-api) | Flask / SQLAlchemy / PostgreSQL | Shared REST API backend powering all clients | https://shoply-api-7wre.onrender.com/api |
