# Data & variable dictionary

This file is the reference for every table, field and variable name in the project. Rows marked "(added)" were not in the original spec.

PostgreSQL is the production database (migrations in `app/migrations/pg/`). SQLite (`app/migrations/sqlite/`) exists only for local development and automated tests and must stay identical in structure. Use these exact names everywhere (database columns in snake_case, code variables in camelCase mapped to them). Do not rename, add, or remove fields without telling me. Also generate this dictionary as docs/DATA_DICTIONARY.md in the project.

### 5.1 Table: products
| Field | Type | Required | Default | Description / Example |
|---|---|---|---|---|
| id | integer, PK, auto-increment | yes | auto | Unique product ID. e.g. 12 |
| name | varchar(120) | yes | - | Product name shown on the card. e.g. "Dried Pusit" |
| description | text (max 500 chars) | yes | - | Short description shown on the card and given to the AI. |
| price | numeric(10,2), must be >= 0 | yes | - | Price in Philippine pesos. e.g. 150.00 |
| category | varchar(60) | no | null | Grouping label. e.g. "Snacks", "Handicrafts", "Bags" |
| image_path | varchar(255) | no | null | Relative path of the uploaded photo. e.g. "/uploads/products/12.webp" |
| ingredients_or_materials | text | no | null | Ingredients for food, materials for crafts. |
| size_or_weight | varchar(60) | no | null | e.g. "250g pack", "Medium" |
| in_stock | boolean | yes | true | false shows an "Out of stock" label. |
| is_visible | boolean | yes | true | false hides the product from the public site and from the AI. |
| sort_order | integer | yes | 0 | Display order on the Product page (lowest first). |
| created_at | timestamptz | yes | now() | Creation time. |
| updated_at | timestamptz | yes | now() | Updated automatically on every edit. |

### 5.2 Table: store_settings (exactly one row, id = 1)
| Field | Type | Required | Description / Example |
|---|---|---|---|
| id | integer, PK | yes | Always 1. |
| store_name | varchar(120) | yes | e.g. "Pasalubong Center" |
| address | text | yes | Full store address. |
| contact_number | varchar(40) | yes | e.g. "09XX XXX XXXX" |
| email | varchar(120) | no | Store email. |
| opening_hours | text | yes | e.g. "Mon-Sat, 8:00 AM - 5:00 PM" |
| how_to_order | text | yes | Plain-language steps to buy (visit, call, message, deliver). Used by the BUY flow and the AI. |
| payment_delivery_info | text | no | Accepted payments, delivery areas and fees. |
| social_links | jsonb | no | e.g. {"facebook": "https://..."} |
| logo_path | varchar(255) | no | Path of the circular header logo. |
| ai_greeting | text | yes | First message shown in the chat. |
| updated_at | timestamptz | yes | Updated automatically. |

### 5.3 Table: gallery_images (Home page photos)
| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | integer, PK, auto-increment | yes | auto | Unique ID. |
| image_path | varchar(255) | yes | - | Uploaded photo path. |
| caption | varchar(160) | no | null | Optional alt text/caption. |
| sort_order | integer | yes | 0 | Display order (lowest first). |
| created_at | timestamptz | yes | now() | Upload time. |

### 5.4 Table: admin_users
| Field | Type | Required | Description |
|---|---|---|---|
| id | integer, PK, auto-increment | yes | Unique ID. |
| username | varchar(50), unique | yes | Login name (3-50 characters). |
| password_hash | varchar(255) | yes | Salted scrypt hash (Werkzeug `generate_password_hash`). Never store or log plain passwords. |
| created_at | timestamptz | yes | Creation time. |
| last_login_at | timestamptz | no | Last successful login. |

### 5.5 Table: chat_logs
| Field | Type | Required | Description |
|---|---|---|---|
| id | bigint, PK, auto-increment | yes | Unique ID. |
| session_id | uuid | yes | Random anonymous ID generated in the browser to group one visitor's messages. No personal data. |
| product_id | integer, FK to products.id, ON DELETE SET NULL | no | Product selected via ASK/BUY, null for general chat. |
| user_message | text | yes | What the customer typed. |
| ai_reply | text | yes | What the AI answered. |
| is_unanswered | boolean, default false | yes | true when the AI said it didn't have the information. Set by having the AI start such replies with the hidden marker [[NO_INFO]], which the backend strips before sending to the customer. Used by the admin filter "Unanswered questions". |
| created_at | timestamptz, default now() | yes | Time of the exchange. |

### 5.6 Chat API variables
POST /api/chat request body:
| Field | Type | Rules |
|---|---|---|
| messages | array of {role, content} | role is "user" or "assistant". content is a non-empty string. Customer ("user") messages are limited to CHAT_MAX_MESSAGE_LENGTH characters; earlier assistant replies sent back as history are limited to 4000 characters. Only the last 10 messages are used, and the last one must be from the user. |
| productId | integer or null | Selected product, or null. Must exist and be visible. |
| sessionId | uuid string | Anonymous browser session ID. |

Response: { reply: string } (or a streamed text response). Error response: { error: string } with an appropriate HTTP status (400 invalid input, 429 rate limited, 500 server/LLM error).

### 5.7 Frontend state variables (chat component)
| Variable | Type | Purpose |
|---|---|---|
| isChatOpen / current route | boolean / string | Whether the chat view is showing. |
| selectedProduct | product object or null | Product chosen via ASK/BUY. null means a general chat. |
| messages | array of {role, content} | Conversation shown in the message box. |
| inputText | string | Current text in the input box. |
| isLoading | boolean | True while waiting for the AI (shows typing indicator). |
| errorMessage | string or null | Shown with a retry button when a request fails. |
| sessionId | uuid string | Generated once per visitor and kept in sessionStorage. |

### 5.8 Environment variable dictionary (.env)
| Variable | Required | Example | Description |
|---|---|---|---|
| NODE_ENV | yes | production | development or production (name kept from the original spec; used by the Flask app too). |
| PORT | no | 3000 | Port the app listens on inside the container. |
| SITE_URL | prod | https://mystore.example | Public URL/domain (used by the reverse proxy and links). |
| LLM_PROVIDER | yes | anthropic | `anthropic`, `openai` (OpenAI or any OpenAI-compatible service) or `mock` (demo mode, no API call, not a real AI). |
| LLM_API_KEY | yes | (secret) | Provider API key. Server-side only. |
| LLM_MODEL | yes | (model name) | Model used for the chat. |
| POSTGRES_USER | yes | pasalubong | Database user. |
| POSTGRES_PASSWORD | yes | (secret) | Database password. |
| POSTGRES_DB | yes | pasalubong_db | Database name. |
| DATABASE_URL | yes | postgresql://user:pass@db:5432/pasalubong_db | Connection string (host is the compose service name "db"). docker-compose.yml builds it from the POSTGRES_* values automatically; fill it in only when running outside Docker. |
| ADMIN_USERNAME | yes | admin | First admin account, created by the seed script. |
| ADMIN_PASSWORD | yes | (secret) | Initial admin password (hashed on creation). |
| SESSION_SECRET | yes | (long random string) | Signs admin session cookies. |
| UPLOAD_DIR | no | /app/uploads | Folder (Docker volume) for uploaded images. |
| MAX_UPLOAD_MB | no | 5 | Maximum image upload size. |
| CHAT_RATE_LIMIT_PER_MIN | no | 10 | Max chat requests per IP per minute. |
| CHAT_MAX_MESSAGE_LENGTH | no | 500 | Max characters per customer message. |
| LLM_BASE_URL | no | https://api.example.com/v1 | Custom API address for OpenAI-compatible services or a proxy. Leave empty for the official APIs. (added) |
| TIMEZONE | no | Asia/Manila | Time zone for "today"/"this week" counts and times shown in the admin panel. Default Asia/Manila. (added) |
| COOKIE_SECURE | no | true | Sends the admin cookie only over HTTPS. Set to true by docker-compose.prod.yml. (added) |
| TRUST_PROXY | no | true | Trust the reverse proxy's X-Forwarded-* headers so rate limits see real visitor IPs. Set to true by docker-compose.prod.yml. (added) |
| SQLITE_PATH | no | dev.sqlite3 | Local development/tests only: use a SQLite file when DATABASE_URL is empty. Never used in Docker. (added) |

List every one of these in .env.example with a comment, and validate them at startup (fail with a clear error message if a required one is missing).
