# Test suite

Run from the repository root on Python 3.12 or newer, after installing
`requirements.txt`. No additional test packages are required.

## Database-free tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The default run executes unit and HTTP boundary tests and explicitly skips
tests marked `integration`. An autouse fixture blocks MySQL connections for
every test without that marker. Test apps override database settings and JWT
keys. These tests cannot connect to the development database.

## MySQL integration tests

Configure the `TEST_DB_*` values in your ignored `.env`, then run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --mysql
```

This command runs both the unit tests and real MySQL integration tests. When
requested explicitly, a missing database/server/credential is a failure, not
a skipped test. Do not run this command against shared development data.

Create a dedicated database such as `boba_shop_test` and a dedicated account
with `SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES` privileges on
that database only. For example, in the MySQL administrator client:

```sql
CREATE DATABASE boba_shop_test CHARACTER SET utf8mb4;
CREATE USER 'boba_test'@'localhost' IDENTIFIED BY 'replace-with-your-own-test-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES
    ON boba_shop_test.* TO 'boba_test'@'localhost';
```

Set `TEST_DB_NAME=boba_shop_test`. The harness checks that the name ends in
`_test`, contains only ASCII letters/digits/underscores, and differs from
`DB_NAME` ignoring case. The application factory also rejects the development
database in a test configuration. Guards execute before the connection opens.

The fixture creates tables using the repository schema, discarding its fixed
`CREATE DATABASE` and `USE` statements. It checks InnoDB storage, deletes only
test tables in foreign-key order, loads seed data, adds the Molly demonstration
menu and test users, and generates test JWTs. Each test uses actual database IDs.
Rows are removed again on teardown. The test database must already exist.

Run the suite serially. These fixtures intentionally share one test database
and are not suitable for pytest-xdist or simultaneous test processes.

## Coverage

| File | Checks |
| --- | --- |
| `tests/test_services.py` | Decimal rounding/totals, request normalization, customization selection, availability, valid/invalid lifecycle transitions, refusal to take over an existing checkout transaction |
| `tests/test_api.py` | Missing/invalid/expired JWTs, invalid identities, filters, JSON 404/405/500 errors, preserved Allow header, configuration/database guards, existing JWT manager preservation |
| `tests/test_integration.py` | Catalog CRUD and soft deletion, pagination/search, seed repeatability, customer/admin roles and ownership, multi-line checkout, server-trusted prices/identity, optional customizations, stored-price snapshots, persistence from a fresh app, order status rules and concurrent updates |

The rollback test temporarily injects an invalid customization foreign key
after preparing valid checkout data. MySQL rejects an actual insert after
the order/item writes have begun. Assertions verify that no parent or child
rows remain and that the service accepts a subsequent valid checkout. No
triggers, global server settings, or production service edits are needed.

Concurrency testing uses separate clients/connections and races customer
cancellation against admin preparation. Exactly one transition must succeed.
This is a correctness test, not a throughput benchmark.

## Current limitations

Registration/login and customization-management routes are placeholders in
this version. The suite checks JWT verification and authorization for the
implemented menu/order endpoints, not HTTP password-based login. Generating
JWTs in fixtures does not prove login works. Add those endpoint tests when
the authentication/customization teammates merge their implementations.

The previously reported 79 business-logic tests were not in the backend branch
available for this change. These committed tests are a new, reproducible suite.
They do not establish compatibility with unpublished test files. No production
load test, payment flow, or external Molly Tea integration is claimed.
