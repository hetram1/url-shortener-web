# Shortly — URL Shortener & Analytics

A full-stack URL shortener with user authentication, custom aliases, link expiration, Redis caching, rate limiting, and click analytics.

## Tech Stack

- **Backend:** Python, Django, Django REST Framework (DRF), PyJWT, `drf-spectacular` (OpenAPI / Swagger)
- **Database:** PostgreSQL (via Django ORM and `psycopg`)
- **Cache & Rate Limiting:** Redis (with automatic fail-open fallback to PostgreSQL)
- **Frontend:** React, TypeScript, Vite
- **Infrastructure:** Docker & Docker Compose

## Project Structure

```text
url-shortener-web/
├── backend/
│   ├── accounts/          # User model, JWT auth, register/login/me endpoints
│   ├── config/            # Django settings, root URL routing, exception handling
│   ├── shortener/         # Url & UrlClick models, CRUD, redirect, cache, analytics
│   ├── manage.py
│   └── requirements.txt
├── frontend/              # React + TypeScript + Vite UI
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

## Quick Start with Docker

1. Copy `.env.example` to `.env` (or review the existing `.env` values):
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL, Redis, and the Django API:
   ```bash
   docker compose up --build -d
   ```
   The API runs on `http://localhost:3001` (Swagger docs at `http://localhost:3001/docs`).
3. Start the React frontend:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:5173`.

## Local Development (Without Docker for API)

Start PostgreSQL and Redis (e.g., `docker compose up -d postgres redis`), then run the Django backend:

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 0.0.0.0:3001
```

## Running Tests

```bash
cd backend
python manage.py test --noinput
```

## API Endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | No | Service health check |
| `GET` | `/docs` | No | Swagger / OpenAPI UI |
| `POST` | `/auth/register` | No | Register a user |
| `POST` | `/auth/login` | No | Login and receive JWT |
| `GET` | `/auth/me` | Yes | Get current user |
| `GET` | `/urls` | Yes | List user URLs (`limit`, `offset`) |
| `POST` | `/urls` | Yes | Create short URL (rate-limited) |
| `PUT` | `/urls/{shortCode}` | Yes | Update owned URL & invalidate cache |
| `DELETE` | `/urls/{shortCode}` | Yes | Delete owned URL & invalidate cache |
| `GET` | `/urls/{shortCode}/analytics` | Yes | Click count, referrers, recent clicks |
| `GET` | `/{shortCode}` | No | Redirect (`302`), cache, and log click |
