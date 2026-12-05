# Phase 7 documentation for Boba Shop Ordering

Boba Shop Ordering is a Flask API backed by MySQL. It supports customer signup and login, menu browsing, plain and customized drinks, checkout, order history, and staff order tracking.

## What changed

- Added customer signup and login with hashed passwords and Bearer tokens. Protected routes use the account’s current database role.
- Added staff controls for maintaining drinks and customizations. Disabling an option removes it from checkout and keeps it available in order history.
- Added order creation, server-side pricing, saved prices, and status updates. Customers can access their own orders and staff can manage the queue.
- Added a dedicated Pytest suite and GitHub Actions workflow. The verified run passed all 104 tests on SQLite and all 104 on MySQL 8.4. [GitHub Actions results](https://github.com/timothyouu/Boba-Shop-Ordering/actions/runs/47503162271)

## Setup

Use Python 3.10 or newer and MySQL 8.4. From the repository root in a Linux or WSL shell, run:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
mysql -u root -p < database/schema.sql
mysql -u root -p < database/seed.sql
```

On Windows PowerShell, activate the environment with `.\.venv\Scripts\Activate.ps1`. You can load the two SQL scripts from the MySQL console with `source database/schema.sql` and `source database/seed.sql`.

Create a MySQL application account with SELECT, INSERT, and UPDATE privileges on `boba_shop.*`. Set its connection details in your local `.env` and set `JWT_SECRET_KEY` to a random value. You can generate one with `python -c "import secrets; print(secrets.token_hex(32))"`.

```sh
python -m flask --app run run
curl http://127.0.0.1:5000/api/v1/health
```

## Project layout

| Path | Purpose |
| --- | --- |
| `app/routes/menu.py` | Menu browsing, option browsing, and admin menu operations |
| `app/routes/auth.py` | Customer signup and login |
| `app/routes/customizations.py` | Staff management of sizes, sweetness, ice, and toppings |
| `app/routes/orders.py` | Order creation, pricing, order history, and status updates |
| `database/` | MySQL schema and sample catalog |
| `tests/` | Pytest fixtures and tests organized by API resource |
| `.github/workflows/backend-tests.yml` | Runs the SQLite and MySQL suites in GitHub Actions |

## API reference

All paths use the `/api/v1` prefix. Send JSON as `Content-Type: application/json`. Successful resource responses use a `data` field. List responses also include `pagination` with `page`, `per_page`, `total`, and `total_pages`. List endpoints default to page 1 and 20 rows. Menu and order errors return an `error` object with `code` and `message`.

| Method and path | Access | Behavior |
| --- | --- | --- |
| POST `/auth/register` | Public | Create a customer account with `name`, `email`, and `password` |
| POST `/auth/login` | Public | Exchange `email` and `password` for an access token |
| GET `/health` | Public | App liveness |
| GET `/db-test` | Public | Development database connectivity check |
| GET `/menu` | Public | Browse drinks. Use `q`, `available=true/false/all`, `page`, or `per_page` |
| GET `/menu/<id>` | Public | Retrieve one drink |
| GET `/menu/options` | Public | Browse available options. Filter by `type` and paginate |
| POST `/menu` | Admin | Create a drink using `name` and `price`, with optional `description` and `is_available` |
| PATCH `/menu/<id>` | Admin | Change supplied drink fields |
| DELETE `/menu/<id>` | Admin | Mark the drink unavailable |
| GET `/customizations` | Admin | List catalog options, including disabled options. Filter by `type` or `available` |
| POST `/customizations` | Admin | Create an option with `name` and `type`, plus optional `extra_price` and `is_available` |
| PATCH `/customizations/<id>` | Admin | Edit an option or change its availability |
| DELETE `/customizations/<id>` | Admin | Mark the option unavailable |
| POST `/orders` | Signed in | Place an order for the caller |
| GET `/orders` | Signed in | List own orders, or all orders for staff. Filter by `status` and paginate |
| GET `/orders/<id>` | Owner or admin | Read the order with its drink lines and customizations |
| PATCH `/orders/<id>/status` | Owner or admin | Update status within the role's allowed transitions |

### Sign up and log in

Register with `POST /api/v1/auth/register`. Provide a name, email, and password of at least eight characters. A public registration always creates a customer. For development, provision a staff role in your local database and log in through the same endpoint.

Send your email and password to `POST /api/v1/auth/login`. Take `data.access_token` from the response and send it as `Authorization: Bearer <token>` on protected requests. Permissions come from the user's current database role.

### From menu to completed order

1. Browse `GET /api/v1/menu` to choose an available drink.
2. Find IDs through `GET /api/v1/menu/options`. Leave customizations out for a plain drink, or pick at most one size, one sweetness level, one ice level, and five distinct toppings per drink line.
3. Send `POST /api/v1/orders` with your bearer token and a JSON body like the example below. Replace IDs with values returned by your catalog. An order accepts 1–20 lines and each line accepts a quantity of 1–20.
4. Expect `201 Created` and a `Location` header for the new order. Read that URL to retrieve the saved order and current status.

```json
{
  "items": [
    {"menu_item_id": 1, "quantity": 2, "customization_ids": [2, 5, 9, 12]}
  ]
}
```

The server calculates and saves the price. For a `5.00` drink with a `0.75` size upgrade and `0.75` topping, two drinks cost `13.00`. Item `unit_price` is the saved base price, each option has its saved `price_at_order`, and `line_total` includes add-ons and quantity. Money is returned as decimal strings. Catalog names come from the current catalog.

Send a status update with a body such as `{"status":"preparing"}`. Admins can move an order through `pending → preparing → ready → completed` and can cancel an order in `pending` or `preparing`. Customers can cancel their own pending orders. Repeating a status update already applied is safe when the role is authorized to request it.

| HTTP status | Typical cause |
| --- | --- |
| 400 | Invalid fields, options, quantity, or status |
| 401 | Missing, invalid, or expired token, or missing user |
| 403 | Another customer's order or an admin-only action |
| 404 | Missing drink or order |
| 409 | Unavailable drink or option, duplicate menu name, or disallowed state transition |

## Backend testing

With `requirements-dev.txt` installed, run the default Pytest suite from the repository root.

```sh
python -m pytest -q
```

| File | Coverage |
| --- | --- |
| `tests/test_auth.py` | Customer registration, login, and use of issued tokens |
| `tests/test_customizations.py` | Staff create, edit, and disable catalog options |
| `tests/test_menu.py` | Health and database checks, menu filtering and pagination, drink and option lookups, and admin menu mutations |
| `tests/test_orders.py` | Pricing, option rules, saved price snapshots, authorization, order history, status changes, and rollback |
| `tests/test_request_errors.py` | Menu validation, malformed requests, expired and invalid tokens, and foreign-key enforcement |
| `tests/test_catalog_and_concurrency.py` | Seed preservation and concurrent status updates |
| `tests/conftest.py` | Seed data, signed JWTs, and per-test database fixtures |

The default backend uses SQLite with temporary databases. The test adapter translates placeholders and the seed upsert, and uses SQLite write transactions to serialize concurrent status updates. MySQL mode runs the same tests using the MySQL connector and original SQL, including the row locks used in production.

### MySQL mode

Start a disposable MySQL 8.4 container from a shell with Docker available. Use the published fixture-only password and marker schema shown here. The port is bound to localhost.

```sh
docker run --rm -d --name boba-phase-six-mysql \
  -p 127.0.0.1:3307:3306 \
  -e MYSQL_ROOT_PASSWORD=boba-phase-six-test-only \
  -e MYSQL_ROOT_HOST=% \
  -e MYSQL_DATABASE=boba_fixture_guard \
  mysql:8.4
```

Wait until `docker logs boba-phase-six-mysql` shows initialization completed and the main server is ready on port 3306. Then run:

```sh
python -m pytest -q --mysql
```

Each test creates and removes a unique schema on that fixture server. Stop the container with `docker stop boba-phase-six-mysql` when finished.
