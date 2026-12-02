<!--
Sync Impact Report:
- Version change: 1.0.0 -> 1.1.0 (Minor: refined principles strictly from full codebase audit and added Documentation & Discoverability principle)
- Modified principles:
  - I. Layered Separation & Modularity -> I. Modular Architecture & Stack Preservation
  - II. API Contract & Schema Integrity -> II. API Design & Data Contract Integrity
  - III. Role-Based Security & Zero-Secret Discipline (NON-NEGOTIABLE) -> III. Role-Based Security & Credential Hygiene (NON-NEGOTIABLE)
  - IV. Verification & Quality Gates -> IV. End-to-End Verification & Testing Discipline
  - V. Design Fidelity, Simplicity & Cloud Observability -> V. UI Consistency & Cloud/Local Simplicity
- Added principles / sections:
  - VI. Living Documentation & Contract Discoverability
- Removed sections: None
- Templates requiring updates: None (dependent templates read constitution at runtime)
- Follow-up TODOs: None
-->

# AgriSmart Constitution

## Core Principles

### I. Modular Architecture & Stack Preservation

All changes MUST preserve AgriSmart's existing dual-stack architecture without introducing
unrequested frameworks or redundant abstractions. On the backend (`backend/app/`), code MUST follow
the established separation across `routers/` (11 FastAPI routers registering endpoints and
dependency injection), `schemas/` (Pydantic v2 request/response contracts), `services/` (`AuthService`,
`ProductService`, `OrderService`, `PaymentService`, `InsightService` encapsulating domain workflows),
`models/` (SQLAlchemy ORM entities), `dependencies/` (OAuth2/JWT & RBAC checks), `database/`
(engine, session lifecycle, seeding), and `core/` (settings and security helpers); non-trivial
business logic and multi-step transactions MUST live in `services/` rather than being duplicated
inside routers. On the Flutter client (`lib/`), state and navigation MUST continue using
`StatefulWidget` and `ChangeNotifier` (`AuthService` coordinating `MainShellScreen`), and UI screens
or sheets under `lib/screens/` and `lib/widgets/` MUST communicate exclusively through `lib/services/`
(`ApiService` facade or domain services), `ApiClient`, and `ApiEndpoints` rather than instantiating
`Dio` or hardcoding API URLs in presentation code. Rationale: preserving established module
boundaries keeps both codebases cohesive, lightweight, and straightforward to maintain.

### II. API Design & Data Contract Integrity

All domain endpoints MUST be mounted under `/api/*`, validate incoming payloads with Pydantic v2
models (supporting field aliases via `AliasChoices` where client/database conventions meet), and
return consistent JSON payloads—including standardized `{"success": false, "message": ..., "detail": ...}`
error envelopes from centralized FastAPI handlers (`RequestValidationError`, `SQLAlchemyError`, and
`Exception` in `backend/app/main.py`). Operational probes (`/`, `/health`, `/api/health`) MUST
support both `GET` and `HEAD` returning `200 OK` with live database and TLS status metadata. Database
models MUST preserve MySQL 8.0 and TiDB Cloud compatibility (`utf8mb4` charset, explicit column
mappings such as `User.name` to `full_name` and `User.password` to `password_hash`, and foreign-key
constraints), and startup seeding (`seed_database_if_empty` in `backend/app/database/seeder.py`) MUST
remain idempotent via row-count guards and `INSERT IGNORE`. Rationale: strict API envelopes and
schema parity prevent silent contract drift between the Flutter client, local MySQL, and cloud
TiDB deployments.

### III. Role-Based Security & Credential Hygiene (NON-NEGOTIABLE)

All user-scoped, farmer, customer-transaction, and administrative routes MUST enforce JWT Bearer
authentication (`get_current_user`) and explicit role authorization (`require_role` for `farmer`,
`customer`, `admin`, or `require_admin`), while intentionally public catalog, AI forecast read, and
health routes remain explicitly scoped. Token validation MUST verify `RevokedToken` (`jti`) state to
honor `/api/auth/logout`, and `AuthService` MUST hash passwords with `bcrypt` (`rounds=12`) and NEVER
store or expose plaintext passwords. Secrets (`JWT_SECRET`, database credentials, TLS keys) MUST be
loaded from environment variables or gitignored `.env` files (raising on missing `JWT_SECRET` at
startup) and MUST NEVER be committed to version control. Remote MySQL/TiDB connections MUST enable
TLS certificate verification via `certifi` or `DB_SSL_CA` unless explicitly disabled via `DB_SSL_MODE`
for local development. On Flutter, JWT tokens and user sessions MUST be stored in
`FlutterSecureStorage` (`encryptedSharedPreferences: true` on Android), using `SharedPreferences`
solely as a headless VM fallback when platform channels are unavailable. Rationale: multi-role
marketplace workflows require strict privilege isolation and zero credential exposure across dev and
production.

### IV. End-to-End Verification & Testing Discipline

Backend changes affecting routes, authentication, schemas, models, or database connectivity MUST pass
the automated FastAPI `TestClient` suite in `backend/test_api.py` (validating health/HEAD probes,
OpenAPI/Docs endpoints, multi-role auth, farmer, customer cart/checkout, admin, AI insights, and
notifications). Flutter changes affecting UI, theme, asset resolution, networking, or token storage
MUST pass `flutter analyze` (against `analysis_options.yaml` / `flutter_lints`) and `flutter test`
(`test/api_client_test.dart`, `test/product_image_test.dart`, and `test/widget_test.dart` including
responsive `AiInsightsScreen` checks across `320px`, `360px`, `375px`, `390px`, and `412px` widths).
Rationale: automated regression verification across both FastAPI endpoints and Flutter widgets catches
contract, auth, and layout defects before deployment.

### V. UI Consistency & Cloud/Local Simplicity

Flutter screens and widgets MUST consume the centralized Material 3 tokens in
`lib/theme/app_colors.dart` (`AppColors`) and `lib/theme/app_theme.dart` (`AppTheme.lightTheme`)
within the `ConstrainedBox(maxWidth: 440)` mobile shell, and resolve product imagery exclusively
through `ProductImageResolver` and `CropVisualWidget` (using `CachedNetworkImage` for HTTP/HTTPS or
`/uploads/...` URLs and bundled `assets/images/` fallbacks for keys). Networking and environment setup
MUST preserve zero-touch parity between local USB Android debugging (`http://127.0.0.1:8000/api`
default via `adb reverse tcp:8000 tcp:8000`, `network_security_config.xml`, `--dart-define=API_BASE_URL`
/ `customBaseUrl` overrides, and local MySQL) and cloud deployment (`DATABASE_URL` parsing, automatic
`certifi` TLS, startup schema check, and idempotent seeding). Rationale: shared theme/asset helpers
and dual-mode defaults eliminate duplication and friction across local debugging and cloud hosting.

### VI. Living Documentation & Contract Discoverability

API endpoints MUST remain self-documenting through FastAPI's OpenAPI specification (`/openapi.json`),
Swagger UI (`/docs`, integrated with `/api/auth/token` OAuth2 password bearer auth), and ReDoc
(`/redoc`), with meaningful `summary`, `tags`, `response_model`, and docstring annotations on every
router operation. Repository documentation (`README.md`, `backend/README.md`), environment templates
(`backend/.env.example`), and SQL reference scripts (`backend/sql/schema.sql`, `backend/sql/seed.sql`)
MUST be kept accurate whenever endpoints, environment variables, database columns, or developer setup
steps change. Rationale: accurate interactive API docs and setup guides keep mobile integration,
QA testing, and cloud configuration reliable without guesswork.

## Technology Stack & Platform Constraints

- **Mobile Client (`lib/`, `android/`, `test/`)**: Flutter and Dart SDK `>=3.0.0 <4.0.0`, Material 3
  (`Roboto` typography, `maxWidth: 440` mobile viewport wrapper), `dio` (`^5.7.0`),
  `flutter_secure_storage` (`^9.2.4`), `shared_preferences` (`^2.3.2`), `cached_network_image`
  (`^3.4.1`), `cupertino_icons` (`^1.0.8`), and `flutter_lints` (`^3.0.0`). Android target builds via
  Gradle Kotlin DSL (`com.example.agrismart`, JVM 17) with `network_security_config.xml` permitting
  local cleartext `127.0.0.1`/`localhost` traffic for USB ADB reverse debugging.
- **Backend API (`backend/`)**: Python 3, FastAPI (`>=0.115.0`), Uvicorn (`>=0.30.0`), SQLAlchemy
  (`>=2.0.0`), PyMySQL (`>=1.1.0`), `cryptography` (`>=43.0.0`), Pydantic (`>=2.8.0`),
  `pydantic-settings` (`>=2.4.0`), `pyjwt` (`>=2.9.0`), `bcrypt` (`>=4.2.0`), `python-multipart`
  (`>=0.0.9`), `python-dotenv` (`>=1.0.1`), `alembic` (`>=1.13.0`), `requests` (`>=2.32.0`),
  `email-validator` (`>=2.0.0`), and `certifi` (`>=2024.0.0`).
- **Database & Deployment**: MySQL 8.0+ (local development) and TiDB Cloud Serverless (production over
  verified TLS) configured via `DATABASE_URL` or `DB_*`/`MYSQL*`/`TIDB_*` settings, with pooled
  SQLAlchemy connections (`pool_pre_ping=True`, `pool_recycle=1800`) and Render-compatible `GET`/`HEAD`
  health probes.
- **Role Model & Core Domains**: Three authenticated roles (`farmer`, `customer`, `admin`) backed by
  `users`, `revoked_tokens`, `farmer_profiles`, `customer_profiles`, `categories`, `products`,
  `product_images`, `cart_items`, `orders`, `order_items`, `payments`, `sales_history`,
  `demand_predictions`, `smart_recommendations`, `supplier_compliances`, `moderation_reports`, and
  `notifications`.

## Development Workflow & Review Gates

- **Spec-Driven Delivery**: Feature enhancements SHOULD follow Spec Kit (`/speckit-specify` ->
  `/speckit-plan` -> `/speckit-tasks` -> `/speckit-implement`) and pass the Constitution Check gate;
  targeted bug fixes MAY proceed directly provided all Core Principles and verification checks pass.
- **Pre-Merge Verification**: Backend edits MUST pass `backend/test_api.py` and keep `/`, `/health`,
  and `/api/health` returning `200 OK` on `GET` and `HEAD`. Flutter edits MUST pass `flutter analyze`
  and `flutter test`.
- **Schema & Environment Sync**: Changes to SQLAlchemy models MUST preserve `Base.metadata.create_all`
  compatibility and keep `backend/sql/schema.sql`, `backend/sql/seed.sql`, and
  `backend/app/database/seeder.py` aligned. Any new `Settings` field in `backend/app/core/config.py`
  MUST be documented in `backend/.env.example` with non-secret placeholder values.

## Governance

This Constitution supersedes ad-hoc conventions across the AgriSmart repository. Every specification,
implementation plan, task list, and code review MUST verify compliance with Core Principles I–VI and
Platform Constraints; any justified exception MUST be recorded with rejected simpler alternatives in
the plan's Complexity Tracking table. Amendments MUST be applied via `/speckit-constitution`, bumping
the semantic version (`MAJOR` for incompatible principle removals or redefinitions, `MINOR` for new
principles or materially expanded guidance, `PATCH` for wording refinements), updating `Last Amended`,
and keeping dependent `.specify/` workflows aligned.

**Version**: 1.1.0 | **Ratified**: 2026-12-02 | **Last Amended**: 2026-12-02
