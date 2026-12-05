# Backend testing

Install the developer requirements from the repository root and run Pytest.

```sh
python -m pip install -r requirements-dev.txt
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

## MySQL mode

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
