# LokVirasat Backend API

Backend service for **LokVirasat**, a cultural heritage discovery, archiving, and community platform focused on Indian folk music, classical dance, architecture, textiles, and oral traditions.

The project was developed for **Smart India Hackathon 2026 (PS 26214)**. The backend provides authentication, cultural content publishing and discovery, social features, communities, media handling, governance workflows, a recommendation feed, and the grounded **AskVirasat** AI assistant.

**API version:** `0.6.0` (as shown in the deployed Swagger documentation).

## Live deployment

| Resource | URL |
|---|---|
| Base API | https://lokvirasat.onrender.com |
| Health check | https://lokvirasat.onrender.com/health |
| Swagger UI | https://lokvirasat.onrender.com/docs |
| OpenAPI JSON | https://lokvirasat.onrender.com/openapi.json |

Use the Swagger UI to inspect the live API's request schemas, parameters, and available routes.

## Technology stack

| Layer | Technology | Purpose |
|---|---|---|
| API framework | FastAPI, Uvicorn | Async REST API |
| Language | Python | Backend implementation |
| Database | Neon Serverless PostgreSQL | Relational application data |
| Database access | SQLAlchemy 2.x (async), asyncpg | Async database connectivity |
| Hosting | Render | Backend application deployment |
| Media storage | Cloudflare R2, boto3 | S3-compatible object storage and presigned URLs |
| Authentication | JWT, Argon2, HttpOnly cookies | Token-based authentication and password hashing |
| Validation | Pydantic | Request and response validation |
| AI assistant | Google Gemini | AskVirasat grounded cultural Q&A |
| Testing | pytest, pytest-asyncio, HTTPX | Automated tests |

## Architecture

```text
                         ┌────────────────────┐
                         │   Client / Frontend│
                         └─────────┬──────────┘
                                   │ HTTPS (API requests)
                         ┌─────────▼──────────┐
                         │ FastAPI on Render │
                         └───┬──────┬─────┬───┘
                             │      │     │
                   ┌─────────▼┐ ┌───▼──┐ ┌▼────────────┐
                   │   Neon   │ │ R2   │ │ Gemini API  │
                   │PostgreSQL│ │Media │ │ AskVirasat   │
                   └──────────┘ └──────┘ └─────────────┘
```

- **Neon PostgreSQL** stores application data, user accounts, content metadata, social relationships, and other relational records.
- **Cloudflare R2** stores uploaded media objects. The backend issues presigned URLs so clients can upload directly to R2 rather than sending large files through the API server (the media bytes travel from client to R2, not via Render).
- **Gemini** powers AskVirasat. The backend retrieves relevant public content to provide grounding for cultural answers.
- **Render** hosts the FastAPI service.

## Features and API modules

### 1. Authentication and authorization — `/auth`

- User registration and login.
- Access-token and refresh-token flow.
- Logout and refresh endpoints.
- Password hashing using Argon2.
- Role-based access control for protected operations.

Main routes: `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`.

### 2. Users and profiles — `/users`

- View and update the authenticated user's profile.
- View public creator profiles.

Main routes: `GET /users/me`, `PATCH /users/me`, `GET /users/{username}`.

### 3. Cultural taxonomy

- Browse regions and cultural categories.

Main routes: `GET /regions`, `GET /categories`.

### 4. Content and discovery — `/contents`

- Unified content support for posts, reels, and articles.
- Content discovery and filtering.
- PostgreSQL full-text search.
- Sorting and content metadata.
- Creating content with a `community_id` requires active membership in that community, in addition to the endpoint's role requirements.

Consult `/docs` for the complete filters and request schemas.

### 5. Social features

- Like and unlike content.
- Create, retrieve, update, and delete comments.
- Follow and unfollow users.
- Save content and access saved items.

Representative routes include `/contents/{content_id}/like`, `/contents/{content_id}/comments`, `/users/{user_id}/follow`, and `/users/me/saved`.

### 6. Media — `/media`

Media uses a presigned upload workflow:

1. Request an upload URL using `POST /media/presign`.
2. Upload the file directly to the returned Cloudflare R2 presigned PUT URL, using the specified content type.
3. Confirm the upload using `POST /media/{media_id}/confirm`.
4. Request an access URL using `GET /media/{media_id}/url`.
5. Mark media as orphaned using `DELETE /media/{media_id}` when appropriate. This does not immediately remove the R2 object.

The administrator-only `POST /media/cleanup` endpoint processes orphaned media and expired pending uploads, attempting to delete their R2 objects and marking their database records as deleted. No automatically scheduled cleanup is assumed.

| Media type | Maximum upload size |
|---|---:|
| Image | 10 MB |
| Audio | 20 MB |
| PDF document | 20 MB |
| Video | 100 MB |

Video duration must be supplied before activation (1–180 seconds). Presigned upload URLs and pending uploads have a 30-minute window; signed GET URLs expire after 5 minutes. Public media can use the configured public base URL; private media uses time-limited signed URLs.

### 7. Communities — `/communities`

- Create, list, and view communities.
- Join and leave communities.
- Manage membership and access to community content.
- Support public and private community workflows.

### 8. Governance and verification

- Researcher verification workflows.
- Heritage review workflows.
- Moderation and reporting functionality.

See `/docs` for the exact route names and permissions.

### 9. Interactions and recommendations

- Record user interaction events and search activity.
- Retrieve user-affinity information.
- Provide a baseline recommendation feed.
- Provide a `for-you` feed using baseline engagement and recency ranking. The recommendation adapter interface supports future hybrid/MMR ranking integration, but that adapter is not wired into the current route.

Representative routes: `POST /interactions`, `POST /interactions/batch`, `POST /interactions/searches`, `GET /interactions/affinity/me`, `GET /recommendations/baseline`, and `GET /recommendations/for-you`.

### 10. AskVirasat — `/virasat`

AskVirasat provides AI-powered cultural Q&A. The backend uses relevant public content as grounding context and returns an answer with source information.

Main route: `POST /virasat/ask`.

## Repository structure

```text
LokVirasat/
├── app/
│   ├── core/
│   │   ├── config.py          # Application settings
│   │   ├── database.py        # Async SQLAlchemy engine and sessions
│   │   ├── rate_limit.py      # Rate-limiting dependency
│   │   ├── security.py        # Password hashing, JWT, authorization
│   │   └── storage.py         # Cloudflare R2 storage integration
│   ├── modules/
│   │   ├── auth/              # Registration, login, refresh, logout
│   │   ├── users/             # User profiles
│   │   ├── taxonomy/          # Regions and categories
│   │   ├── contents/          # Posts, reels, articles, discovery
│   │   ├── social/            # Likes, comments, follows, saved content
│   │   ├── media/             # Media upload and access workflow
│   │   ├── interactions/      # Interaction and search tracking
│   │   ├── communities/       # Communities and membership
│   │   ├── governance/        # Verification, reviews, moderation
│   │   ├── virasat/           # AskVirasat
│   │   └── recommendations/   # Baseline feed and ranking adapter interface
│   └── main.py                # FastAPI application entry point
├── db/
│   ├── migrations/            # SQL schema migrations
│   ├── run_migrations.py      # Migration runner
│   ├── seed.sql               # Seed data
│   └── seed_dev_users.py      # Development test accounts
├── openapi.json               # Checked-in OpenAPI snapshot
├── tests/                     # Automated tests
├── .env.example               # Currently empty; see environment setup below
├── requirements.txt
└── pytest.ini
```

## Local setup

### 1. Clone the repository

```bash
git clone https://github.com/Sanddyyy-x/LokVirasat.git
cd LokVirasat
```

### 2. Create and activate a virtual environment

**Windows PowerShell**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
python -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root using the settings below and supply your own credentials. The checked-in `.env.example` is currently empty.

```dotenv
# Neon PostgreSQL
# Runtime URL must be compatible with asyncpg.
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@HOST/DB?ssl=require

# Direct PostgreSQL URL for migration/DDL operations
DIRECT_DATABASE_URL=postgresql://USER:PASSWORD@HOST/DB?sslmode=require

APP_ENV=development
CORS_ORIGINS=http://localhost:3000,http://localhost:5173

# JWT
JWT_SECRET_KEY=replace-with-a-strong-random-secret
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7

# Cloudflare R2
R2_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
R2_ACCESS_KEY_ID=<your-r2-access-key>
R2_SECRET_ACCESS_KEY=<your-r2-secret-key>
R2_PUBLIC_BUCKET=lokvirasat-public
R2_PRIVATE_BUCKET=lokvirasat-private
R2_PUBLIC_BASE_URL=https://<your-public-media-domain>

# AskVirasat
GEMINI_API_KEY=<your-gemini-api-key>
GEMINI_MODEL=gemini-3.5-flash-lite
```

Use the actual connection strings, bucket names, and credentials from your own Neon and Cloudflare accounts. Do not commit `.env` or expose secrets in source control.

### 5. Run database migrations and seed data

```bash
python db/run_migrations.py
```

The migration runner applies the project's SQL migrations and runs the configured seed process. For local development, the separate `db/seed_dev_users.py` script provisions the `dev_member` and `dev_creator` test accounts with hashed passwords:

```bash
python db/seed_dev_users.py
```

Use `seed_dev_users.py` only with a dedicated development or test database. Review `seed.sql` before running the migration runner against production.

### 6. Start the development server

```bash
uvicorn app.main:app --reload
```

Local API documentation:

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Health check: http://127.0.0.1:8000/health

## Running tests

```bash
pytest -v
```

Configure the required environment variables and database schema before running integration tests. Prefer a dedicated development/test database rather than your production database.

## Authentication overview

- Passwords are hashed using Argon2.
- The API uses JWT access tokens.
- The refresh token is issued using an HttpOnly cookie.
- Protected endpoints use bearer-token authentication.
- Access and refresh token lifetimes default to 15 minutes and 7 days respectively and are configurable through environment variables.

For browser-based clients, configure the frontend origin in `CORS_ORIGINS` and ensure credentialed requests are handled correctly by the client and server.

## Cloudflare R2 configuration notes

- R2 is S3-compatible and is accessed by the backend through `boto3`.
- Configure the R2 endpoint, access key, secret key, and bucket names in the environment.
- Configure bucket CORS to allow uploads from the frontend origin using the required HTTP method and headers.
- Keep R2 credentials on the server. The client should receive presigned URLs, not storage credentials.
- Use the public base URL only for objects intended to be publicly accessible.

## Deployment on Render

For a Render web service connected to the repository:

**Build command**

```bash
pip install -r requirements.txt
```

**Start command**

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Set the required environment variables in the Render dashboard, including `APP_ENV=production` to enable production refresh-cookie settings. Ensure the Neon database is reachable, R2 credentials and bucket configuration are correct, and the frontend origins are listed in `CORS_ORIGINS`.

Run database migrations against the intended Neon database before relying on the deployed API. Configure `/health` as the service health-check path if using Render health checks.

## Current status and known limitations

- Refresh requests issue replacement tokens, but previous refresh tokens are not revoked server-side. Dedicated CSRF protection is not yet implemented.
- Logout attempts to clear the refresh cookie, but the handler currently returns a different response object from the one receiving the deletion header. Verify browser logout end-to-end and correct the response handling and production cookie attributes before relying on it.
- The `for-you` feed currently uses the baseline ranking adapter; personalized hybrid/MMR ranking is not yet connected.
- `GET /users/me/liked` is not implemented. Applicable feed/detail responses include `is_liked`; likes are toggled using `POST` and `DELETE /contents/{content_id}/like`.
- The live `/docs` reflects the running application, while the checked-in root-level `openapi.json` snapshot may lag behind.

## Operational and security notes

- Never commit `.env`, database passwords, JWT secrets, R2 keys, or Gemini API keys.
- Use HTTPS for deployed clients and keep secrets in Render environment variables.
- Use a strong, randomly generated JWT secret.
- Restrict CORS to the frontend origins that actually need access.
- Neon stores relational application data; Cloudflare R2 stores media objects.
- The API's in-memory rate limiter may not provide shared limits across multiple service instances. Consider a shared rate-limiting store if scaling horizontally.
- Keep API documentation and this README synchronized with the routes and configuration in the codebase. Refresh the checked-in OpenAPI snapshot only after exporting the current schema.

## API reference

The interactive Swagger documentation is the authoritative reference for the deployed API:

https://lokvirasat.onrender.com/docs
