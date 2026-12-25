# Twiggy Genie API Documentation

Interactive Swagger UI is served at `http://127.0.0.1:8080/docs`.

## Authentication
Supply `X-User-Token: <token>` (or `Authorization: Bearer <token>`) returned by `/api/auth/register` or `/api/auth/login`. Invalid tokens always return `401 Unauthorized`. For frictionless local demo browsing, omitted headers resolve to the seeded demo profile (`demo@twiggygenie.ai`).

## REST Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service status, DB counts, MCP endpoint, LLM status |
| `GET` | `/api/dataset/stats` | Dataset validation report and summary statistics |
| `POST` | `/api/auth/register` | Create user account + private cart |
| `POST` | `/api/auth/login` | Authenticate and obtain session token |
| `GET` / `PUT` | `/api/auth/me` | View or update user profile, diet, allergens, budget |
| `GET` | `/api/restaurants` | Search restaurants (`q`, `city`, `cuisine`, `only_open`, `diet`, `exclude_allergens`) |
| `GET` | `/api/restaurants/{id}` | Restaurant details + ETA |
| `GET` | `/api/restaurants/{id}/menu` | Filtered menu for restaurant (e.g. `R001`) |
| `GET` | `/api/dishes` | Search all dishes with safety filters |
| `GET` | `/api/recommendations` | Personalized dish recommendations |
| `GET` / `POST` / `DELETE` | `/api/cart` | View, mutate (`add`, `update`, `remove`, `clear`), or clear cart |
| `POST` | `/api/orders/preview` | Compute taxes, delivery, ETA, allergen warnings, and `confirmation_token` |
| `POST` | `/api/orders` | Place order (requires `confirmed=True`, `confirmation_token`, optional `idempotency_key`) |
| `GET` | `/api/orders` | List authenticated user's orders |
| `GET` | `/api/orders/{id}/track` | Track order status & timeline (owner-only) |
| `POST` | `/api/orders/{id}/cancel` | Cancel cancellable order (owner-only) |
| `POST` | `/api/agent/chat` | Conversational LangGraph AI ordering backed by 8 MCP tools |
| `GET` | `/api/agent/history/{session_id}` | Retrieve user-scoped conversation history |

## MCP Endpoint
- **Streamable HTTP:** `http://127.0.0.1:8001/mcp`
- **Tools:** `search_restaurants`, `get_menu`, `manage_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`, `get_recommendations`.
