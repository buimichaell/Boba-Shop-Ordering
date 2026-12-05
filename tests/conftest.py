"""Isolated app fixtures; real MySQL is opt-in and restricted to a test DB."""
import os
from pathlib import Path
import re

import mysql.connector
import pytest
from flask_jwt_extended import create_access_token
from werkzeug.security import generate_password_hash

from app import create_app

ROOT = Path(__file__).resolve().parents[1]
TABLES = ("order_item_customizations", "order_items", "orders", "customizations", "menu_items", "users")
TEST_SECRET = "pytest-only-jwt-secret-" * 3


def pytest_addoption(parser):
    parser.addoption("--mysql", action="store_true", help="Run integration tests on TEST_DB_NAME.")


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--mysql"):
        for item in items:
            if item.get_closest_marker("integration"):
                item.add_marker(pytest.mark.skip(reason="Pass --mysql to run real MySQL integration tests."))


@pytest.fixture(autouse=True)
def forbid_unit_database_access(request, monkeypatch):
    if not request.node.get_closest_marker("integration"):
        def forbidden(*args, **kwargs):
            pytest.fail("Unit tests must not access MySQL; use the integration marker and --mysql.")
        monkeypatch.setattr(mysql.connector, "connect", forbidden)


@pytest.fixture
def app():
    return create_app({"TESTING": True, "DB_NAME": "boba_unit_test", "DB_HOST": "invalid.test",
                       "DB_USER": "unit_only", "DB_PASSWORD": "unit_only",
                       "JWT_SECRET_KEY": TEST_SECRET}, config_name="testing")


@pytest.fixture
def client(app):
    return app.test_client()


def validate_test_database(name, development_name):
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_]+_test", name)
            or name.casefold() == (development_name or "").casefold()):
        raise ValueError("TEST_DB_NAME must end in _test and differ from DB_NAME.")
    return name


def execute_setup(cursor, filename):
    # These repository scripts contain no semicolons within string literals.
    # Strip comments and the original database selection before execution.
    sql = (ROOT / "database" / filename).read_text(encoding="utf-8-sig")
    sql = re.sub(r"(?m)^\s*--[^\n]*", "", sql)
    for statement in sql.split(";"):
        statement = statement.strip()
        if not statement or re.match(r"(?i)^(CREATE\s+DATABASE|USE\s+)", statement):
            continue
        cursor.execute(statement)


def clear_test_tables(db):
    with db.cursor() as cursor:
        for table in TABLES:  # Server-owned identifiers, in FK dependency order.
            cursor.execute(f"DELETE FROM {table}")


@pytest.fixture(scope="session")
def mysql_app(request):
    if not request.config.getoption("--mysql"):
        pytest.skip("Pass --mysql to run integration tests.")
    result = create_app({"JWT_SECRET_KEY": TEST_SECRET}, config_name="testing")
    validate_test_database(result.config["DB_NAME"], os.getenv("DB_NAME"))
    if not result.config.get("DB_USER") or not result.config.get("DB_HOST"):
        pytest.fail("Configure TEST_DB_HOST, TEST_DB_PORT, TEST_DB_USER, TEST_DB_PASSWORD and TEST_DB_NAME.")
    return result


@pytest.fixture(scope="session")
def password_hash():
    return generate_password_hash("pytest-only-account-password")


@pytest.fixture
def case(mysql_app, password_hash):
    config = mysql_app.config
    # Repeat the guard immediately before the only direct test connection.
    validate_test_database(config["DB_NAME"], os.getenv("DB_NAME"))
    db = mysql.connector.connect(host=config["DB_HOST"], port=config["DB_PORT"],
                                 user=config["DB_USER"], password=config["DB_PASSWORD"],
                                 database=config["DB_NAME"], autocommit=True, connection_timeout=5)
    try:
        with db.cursor() as cursor:
            execute_setup(cursor, "schema.sql")
            cursor.execute("SELECT ENGINE FROM information_schema.tables WHERE table_schema = DATABASE()")
            if any(row[0] != "InnoDB" for row in cursor.fetchall()):
                pytest.fail("Integration tables must use transactional InnoDB storage.")
        clear_test_tables(db)
        with db.cursor() as cursor:
            execute_setup(cursor, "seed.sql")
            for name, role in (("customer", "customer"), ("other", "customer"), ("admin", "admin")):
                cursor.execute("INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, %s)",
                               (name, name + "@example.test", password_hash, role))
        result = mysql_app.test_cli_runner().invoke(args=["menu", "seed-molly"])
        assert result.exit_code == 0, result.output
        with db.cursor(dictionary=True) as cursor:
            cursor.execute("SELECT * FROM users")
            users = {row["name"]: row for row in cursor.fetchall()}
            cursor.execute("SELECT * FROM menu_items")
            menu = {row["name"]: row for row in cursor.fetchall()}
            cursor.execute("SELECT * FROM customizations")
            options = {row["name"]: row for row in cursor.fetchall()}
        with mysql_app.app_context():
            headers = {name: {"Authorization": "Bearer " + create_access_token(identity=str(user["id"]))}
                       for name, user in users.items()}
        payload = {"items": [{"menu_item_id": menu["Premium Jasmine Milk Tea"]["id"], "quantity": 2,
                              "customization_ids": [options[name]["id"] for name in
                                                    ("Large", "50%", "Less Ice", "Boba")]}]}
        yield dict(app=mysql_app, db=db, client=mysql_app.test_client(), users=users,
                   menu=menu, options=options, headers=headers, payload=payload)
    finally:
        # Roll back leaked transactions from failures before deleting test data.
        db.rollback()
        clear_test_tables(db)
        db.close()
