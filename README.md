# Boba Shop Ordering API

A Flask/MySQL REST API for browsing drinks, creating customized orders, and
tracking preparation. This branch combines the backend services with the menu
and ordering blueprints and adds a reproducible pytest suite.

## Current implementation

- Public menu search, detail, pagination, and customization-option browsing.
- Administrator menu creation, updates, and soft deletion.
- Customer checkout using the shared pricing/validation/transaction service.
- Customer order history and ownership checks.
- Administrator preparation updates and customer cancellation of pending orders.
- Central JSON errors, JWT verification, and MySQL price snapshots.

**Still to implement:** HTTP registration/login and customization-management
CRUD. Their route files remain placeholders. The local demo-token script below
supports demonstrations but does not replace registration/login.

## Prerequisites

- Python 3.12 or newer. Verify your interpreter version before creating a venv.
- MySQL 8.0.16+ with InnoDB (8.4 LTS recommended).
- A terminal opened at the repository root, containing `app/` and
  `requirements.txt`, rather than inside `app/routes/`.

## 1. Create a virtual environment and install dependencies

Windows PowerShell, with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

macOS/Linux, using a Python 3.12+ interpreter:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

Commands below use Windows paths. On macOS/Linux, replace
`.\.venv\Scripts\python.exe` with `.venv/bin/python`.
Activation is optional when calling the virtual environment's Python directly.

## 2. Configure your own environment

Edit the ignored `.env` with your own `DB_*` and `TEST_DB_*` settings.
Use different database names and preferably different accounts for development
and testing. MySQL normally listens on port 3306; use your server's actual port.

Set `APP_ENV=development` for local development. Supported environments are
`development`, `testing`, and `production`. Production disables Flask debug mode.

Generate a random JWT signing secret:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(40))"
```

Put the generated value in `JWT_SECRET_KEY` in your own `.env`.
Never commit actual credentials, access tokens, `.env`, or `.venv/`.

## 3. Initialize and seed MySQL

Start MySQL. Open its administrator client from the repository root:

```text
mysql -u root -p
```

Inside that client, run:

```sql
SOURCE database/schema.sql;
SOURCE database/seed.sql;

CREATE USER 'boba_app'@'localhost' IDENTIFIED BY 'replace-with-your-development-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON boba_shop.* TO 'boba_app'@'localhost';

CREATE DATABASE boba_shop_test CHARACTER SET utf8mb4;
CREATE USER 'boba_test'@'localhost' IDENTIFIED BY 'replace-with-your-test-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES
    ON boba_shop_test.* TO 'boba_test'@'localhost';
```

For existing accounts/databases, reuse your configured credentials rather than
rerunning CREATE USER. The schema uses CREATE TABLE IF NOT EXISTS and the seed
preserves existing catalog rows. These scripts are initialization, not migrations.

Set the corresponding passwords in `.env`. Set `DB_NAME=boba_shop` and
`TEST_DB_NAME=boba_shop_test`. The integration fixture creates tables in the
already-created test database and never selects the development database.

Optionally add six Molly Tea-inspired demonstration drinks:

```powershell
.\.venv\Scripts\python.exe -m flask --app app:create_app menu seed-molly
```

Drink names draw on the [official Molly Tea menu](https://usa.mollytea.com/product-categories/).
Prices and customization policies are student-project examples. The command
preserves existing rows. This project has no affiliation or external ordering
connection with Molly Tea.

## 4. Run the API

```powershell
.\.venv\Scripts\python.exe -m flask --app app:create_app routes
.\.venv\Scripts\python.exe -m flask --app app:create_app run
```

Leave Flask running in that terminal. Open the following URL in a browser:

[http://127.0.0.1:5000/api/v1/menu](http://127.0.0.1:5000/api/v1/menu)

The root URL `/` has no page and returns 404. A second terminal can make requests:

```powershell
Invoke-RestMethod "http://127.0.0.1:5000/api/v1/menu"
```

Flask's development server is for local development. Press Ctrl+C to stop it.

## 5. Test authenticated requests locally

Until the authentication routes are merged, create local demonstration
accounts and capture their JWTs from a second PowerShell terminal:

```powershell
$customerToken = .\.venv\Scripts\python.exe scripts/demo_token.py --role customer
$adminToken = .\.venv\Scripts\python.exe scripts/demo_token.py --role admin
```

The script creates a new local account on each run with a random, hashed
password and prints only its JWT. It requires a configured JWT_SECRET_KEY.
It is a local development tool, not an HTTP login route.
Tokens are credentials. Store them only in your local terminal/Postman environment.

Bash equivalent:

```bash
customerToken=$(.venv/bin/python scripts/demo_token.py --role customer)
adminToken=$(.venv/bin/python scripts/demo_token.py --role admin)
```

Import [the Postman collection](docs/boba.postman_collection.json) and set
`customerToken` and `adminToken` locally. Send the menu/options requests first
to populate actual catalog IDs. Successful creation requests save their
resource IDs for subsequent detail/update/delete requests.

The [API reference](docs/api.md) includes every implemented endpoint, its
authorization requirements, request formats, error responses, and status rules.

## 6. Run pytest

Unit and HTTP-boundary tests, without MySQL access:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Full suite, including the dedicated MySQL database:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --mysql
```

Validation for this change: **84 passed, 48 skipped** in the default run and
**132 passed** with MySQL enabled. Integration tests delete and reseed only the
dedicated test database. Run serially. See [test setup, safeguards and
limitations](docs/testing.md).

The reported 79-test teammate suite was not committed in the available backend
branch. The suite here is new and does not claim to have executed those files.

## Troubleshooting

- Python path not found: confirm the terminal is at the project root and that
  `.venv/Scripts/python.exe` exists there.
- No module named Flask: install requirements using that same venv's Python.
- Missing `app.errors` or `app.services`: use the merged backend, not standalone
  route files placed on the old main snapshot.
- SyntaxError containing `<<<<<<<`: resolve the Git merge markers before running.
- Connection refused: start Flask before making HTTP calls.
- 404 at `/`: open `/api/v1/menu`.
- Database error: verify MySQL is running and your DB host, port, account,
  password, schema and grants match `.env`.
- 401 on orders: send an unexpired customer Bearer token.
- 403 on checkout: use a customer account. Administrators cannot place orders
  under the shared checkout service's rules.
- Tests fail connecting to MySQL: check the separate TEST_DB_* settings. An
  explicit --mysql run fails when integration setup is unavailable.

## Team integration and remaining scope

The route adapters call the shared services in `app/services/`. Checkout
owns its transaction, so token verification does not perform a database read
before calling that service. Role/ownership checks for other routes read MySQL.

Payments, delivery, ingredient stock reservation, and load benchmarking are
outside this implementation. Registration/login, customization CRUD, a production
deployment, and the report/presentation remain team responsibilities.
Commit actual contributions under each teammate's own Git identity. Document
AI assistance and externally sourced material according to the course policy.
