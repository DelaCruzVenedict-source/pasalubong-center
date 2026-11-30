# Pasalubong Center website

A mobile-first website for a local products store, with:

- **Home** page (photo gallery) and **Product** page (2-column product cards) that follow the design mockup
- An **AI assistant** that answers questions about the products. The **ASK** button on each product opens the chat with that product selected. The **CHAT** button (which replaced CART) opens the same chat with no product selected. There is no shopping cart.
- An **admin panel** at `/admin` for staff: products, photos, store info, chat logs
- Everything runs in **Docker** with a PostgreSQL database

Tech: Python (Flask) pages, plain CSS/JavaScript, PostgreSQL, Docker Compose.

---

## 1. First-time setup

You need [Docker](https://docs.docker.com/get-docker/) (Docker Desktop on Windows/Mac, Docker Engine + Compose on Linux).

1. Copy the example settings file:

   ```
   cp .env.example .env
   ```

2. Open `.env` in a text editor and fill in:
   - `SESSION_SECRET`: a long random text. Make one with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`
   - `POSTGRES_PASSWORD` and `ADMIN_PASSWORD`: choose your own (database password: letters and numbers only)
   - `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`: your AI provider details. To just try the site, leave `LLM_PROVIDER=mock`. This is a simple keyword demo, **not** a real AI.

3. Start everything:

   ```
   docker compose up --build
   ```

4. Open <http://localhost:8000>. The admin panel is at <http://localhost:8000/admin>. Log in with `ADMIN_USERNAME` / `ADMIN_PASSWORD` from your `.env`, then change the password under **Password**.

The first start creates the tables, 6 sample products, 3 sample photos and your admin account. Later starts do not repeat this or overwrite your changes.

Stop with `Ctrl+C` (or `docker compose down`). Your data is kept in Docker volumes, so `docker compose down` and `up` again loses nothing. (`docker compose down -v` **does** delete the data.)

## 2. Using the admin panel

| Where | What you can do |
|---|---|
| **Products** | Add, edit, delete, search. Click "In stock"/"Visible" to toggle. Arrows change the order on the Product page. Upload a photo (JPG, PNG, WEBP). |
| **Gallery** | Add, delete and reorder the photos on the Home page. |
| **Store settings** | Name, address, contact, hours, "how to order", payment/delivery, AI greeting, social links, logo. The footer and the AI use these. |
| **Chat logs** | What customers asked and what the AI answered. Filter by date, product, or **Unanswered only** to see what the AI could not answer, then add that information to the product or store settings. You can delete old logs. |
| **Password** | Change your admin password. |

Changes show on the site and in the AI **immediately**. The AI reads the products and store info from the database on every message. Hidden products are not shown and the AI does not know about them.

**Forgot the admin password?** Put a new `ADMIN_PASSWORD` in `.env`, then run:

```
docker compose run --rm app python -m app.manage reset-admin
```

## 3. How the AI assistant works

- The customer chats on `/chat`. Their message history (last 10 messages) goes to `POST /api/chat`.
- The server builds a prompt from the current store info and visible products, tells the model to answer **only** from that data, in the customer's language (English, Filipino or Hiligaynon), and to say so honestly when it does not know.
- When the AI cannot answer, it adds a hidden marker. The marker is removed before the customer sees the reply and the chat is flagged **Unanswered** in the admin logs.
- The API key stays on the server (in `.env`). It never reaches the browser.
- Rate limit: `CHAT_RATE_LIMIT_PER_MIN` requests per visitor per minute. Message length limit: `CHAT_MAX_MESSAGE_LENGTH`.
- The **BUY** button opens the chat with "I'd like to buy ..." and the AI explains how to order using your "How to order" text. There is no online checkout. To change this, edit `chat.js` (the `intent` handling) and `products.html`.

Providers: `anthropic` (Anthropic API), `openai` (OpenAI or any OpenAI-compatible service; set `LLM_BASE_URL` for non-OpenAI ones), `mock` (demo only).

## 4. Development with hot reload

```
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
```

Edit files in `app/` and the site reloads. Do not use this setup in production (debug mode is on).

Run the automated tests (no Docker, database server or API key needed; they use SQLite and the mock AI):

```
pip install -r requirements.txt pytest
pytest -q
```

## 5. Deploying to a cheap VPS (with HTTPS)

1. Rent a small Linux VPS (1 GB RAM is enough), install Docker, and point your domain's DNS **A record** to the server's IP address.
2. Copy this project folder to the server (for example with `git` or `scp`), then create `.env` from `.env.example`. Set `SITE_URL=https://yourdomain.com`, `LLM_PROVIDER` etc.
3. Start it:

   ```
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
   ```

   Caddy gets a free HTTPS certificate automatically. Ports 80 and 443 must be open in the server firewall. The admin cookie is set to HTTPS-only in this mode.
4. Update later: copy the new files, run the same command again.

Free/cheap options: any VPS provider (DigitalOcean, Hetzner, Vultr, Contabo, ...). Check current prices yourself. The site itself has no per-visit cost except your AI provider's usage.

## 6. Backup and restore

**Database** (run these on the machine where Docker runs):

```
# backup
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > backup-$(date +%F).sql

# restore (this replaces the current data; stop the app first)
docker compose stop app
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\"" -c "CREATE DATABASE \"$POSTGRES_DB\""'
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < backup-2026-01-31.sql
docker compose start app
```

**Uploaded photos** (the `uploads` volume):

```
# backup
docker compose exec -T app tar czf - -C /app/uploads . > uploads-$(date +%F).tar.gz

# restore
docker compose exec -T app tar xzf - -C /app/uploads < uploads-2026-01-31.tar.gz
```

Keep backups somewhere other than the server. Test a restore once before you need it.

## 7. Security notes

- `.env` holds your secrets. Never commit or share it. It is excluded from git and from the Docker image.
- Admin: login with rate limiting, hashed passwords, HTTP-only session cookie, CSRF protection on every change, and every `/admin` route checks the login on the server.
- Uploads: only JPG/PNG/WEBP, size-limited, verified as real images, re-encoded and renamed.
- Customer chats are stored without names or contact details. Tell your customers that chats are kept to improve the service, and delete old logs regularly.
- The rate limiters live in the app's memory, so the app runs as one process (several threads). If you ever need more than one app container, move the limiter to Redis.

## 8. Project layout

```
app/
  __init__.py      app factory, security headers, error pages
  public.py        Home, Product, Chat pages + /api/chat
  admin.py         admin panel
  llm.py, prompts.py   AI providers and the system prompt
  db.py, manage.py     database layer, migrations, seed data
  migrations/pg/   PostgreSQL schema (production)
  migrations/sqlite/   same schema for local tests only
  templates/, static/
tests/             automated tests
docker/            entrypoint script and Caddy config
docs/DATA_DICTIONARY.md   every table, field and variable
Dockerfile, docker-compose.yml (+ .dev.yml, .prod.yml), .env.example
```
