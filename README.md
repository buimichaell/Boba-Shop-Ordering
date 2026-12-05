# Boba Shop Ordering

A Flask and MySQL backend for customer signup, boba menu browsing, drink customization, ordering, and staff order tracking.

- [Phase 7 documentation](phase-seven.md) covers setup, the API, and backend testing.
- [Repository sync guide](update.md) explains how to bring the verified code and docs into another repository.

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

## Tests

```sh
python -m pytest -q
```

The default suite uses Flask's test client and a temporary SQLite database through a small SQL adapter. It exercises requests, authentication, persistence, and rollback. Run the same suite with `python -m pytest -q --mysql` against the disposable MySQL service described in the [testing guide](docs/testing.md) to check MySQL-specific SQL.

## Project layout

| Path | Purpose |
| --- | --- |
| `app/routes/menu.py` | Menu browsing, option browsing, and admin menu operations |
| `app/routes/auth.py` | Customer signup and login |
| `app/routes/customizations.py` | Staff management of sizes, sweetness, ice, and toppings |
| `app/routes/orders.py` | Order creation, pricing, order history, and status updates |
| `database/` | MySQL schema and sample catalog |
| `tests/` | Pytest fixtures and tests organized by API resource |
| `docs/` | API walkthrough and testing guide |

See the [API guide](docs/api.md) for endpoint, permission, and order examples. Phases six and seven add the order implementation, backend tests, and documentation on top of [the preceding upstream commit `2db3484`](https://github.com/buimichaell/Boba-Shop-Ordering/commit/2db34845e0890ef6aae396a127f0a5acdf463a66).
