from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import re
import sqlite3
from typing import ClassVar
from uuid import uuid4

from flask import Flask
from flask.testing import FlaskClient
from flask_jwt_extended import create_access_token
from mysql import connector
from mysql.connector.abstracts import MySQLConnectionAbstract
import pytest


SCHEMA = Path(__file__).resolve().parents[1] / "database" / "schema.sql"
# These published credentials belong exclusively to the disposable MySQL test server.
MYSQL_OPTIONS = {
    "host": "127.0.0.1",
    "port": 3307,
    "user": "root",
    "password": "boba-phase-six-test-only",
    "database": "boba_fixture_guard",
}
CUSTOMER_ID = 1
OTHER_CUSTOMER_ID = 2
ADMIN_ID = 3
USER_IDS = {"customer": CUSTOMER_ID, "other_customer": OTHER_CUSTOMER_ID, "admin": ADMIN_ID}

Parameters = Sequence[object]
Row = dict[str, object]


def _sqlite_statement(statement: str) -> str:
    # SQLite has no MySQL row locks. Use --mysql to exercise the unmodified SQL.
    statement = re.sub(r"\s+FOR (?:SHARE|UPDATE)\s*$", "", statement)
    statement = statement.replace(
        " ON DUPLICATE KEY UPDATE name = menu_items.name", " ON CONFLICT(name) DO NOTHING"
    )
    return statement.replace("%s", "?")


def _sqlite_parameters(parameters: Parameters) -> tuple[object, ...]:
    return tuple(str(value) if isinstance(value, Decimal) else value for value in parameters)


def _decimal_from_sqlite(value: bytes) -> Decimal:
    return Decimal(value.decode())


def _timestamp_from_sqlite(value: bytes) -> datetime:
    return datetime.fromisoformat(value.decode())


class SQLiteCursor:
    def __init__(self, cursor: sqlite3.Cursor) -> None:
        self._cursor = cursor

    def __enter__(self) -> SQLiteCursor:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def lastrowid(self) -> int | None:
        return self._cursor.lastrowid

    def execute(self, statement: str, parameters: Parameters = ()) -> None:
        try:
            self._cursor.execute(_sqlite_statement(statement), _sqlite_parameters(parameters))
        except sqlite3.IntegrityError as error:
            errno = 1062 if str(error).startswith("UNIQUE constraint failed:") else None
            raise connector.IntegrityError(str(error), errno=errno) from error

    def executemany(self, statement: str, parameters: Sequence[Parameters]) -> None:
        try:
            self._cursor.executemany(
                _sqlite_statement(statement), map(_sqlite_parameters, parameters)
            )
        except sqlite3.IntegrityError as error:
            raise connector.IntegrityError(str(error)) from error

    def fetchone(self) -> Row | None:
        row = self._cursor.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[Row]:
        return [dict(row) for row in self._cursor.fetchall()]

    def close(self) -> None:
        self._cursor.close()


class SQLiteConnection:
    def __init__(self, path: Path) -> None:
        self._connection = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")

    @property
    def in_transaction(self) -> bool:
        return self._connection.in_transaction

    def start_transaction(self) -> None:
        # SQLite serializes write transactions before they read the order status.
        self._connection.execute("BEGIN IMMEDIATE")

    def cursor(self, *, dictionary: bool = False) -> SQLiteCursor:
        assert dictionary, "The application and test fixtures use dictionary cursors"
        return SQLiteCursor(self._connection.cursor())

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()


def _schema_statements(*, use_mysql: bool) -> list[str]:
    schema = re.sub(r"(?m)^--[^\n]*", "", SCHEMA.read_text(encoding="utf-8"))
    statements = [statement.strip() for statement in schema.split(";") if statement.strip()]
    statements = [
        statement
        for statement in statements
        if not statement.upper().startswith(("CREATE DATABASE ", "USE "))
    ]
    if use_mysql:
        return statements

    def sqlite_column(match: re.Match[str]) -> str:
        column, values = match.groups()
        return f"{column} TEXT CHECK ({column} IN ({values}))"

    return [
        re.sub(r"(\w+)\s+ENUM\s*\(([^)]+)\)", sqlite_column, statement)
        .replace("INT AUTO_INCREMENT PRIMARY KEY", "INTEGER PRIMARY KEY")
        for statement in statements
    ]


DatabaseConnection = SQLiteConnection | MySQLConnectionAbstract


class TestDatabase:
    __test__ = False
    order_tables: ClassVar[tuple[str, ...]] = (
        "orders",
        "order_items",
        "order_item_customizations",
    )

    def __init__(self, connection: DatabaseConnection, *, use_mysql: bool) -> None:
        self.connection = connection
        self.use_mysql = use_mysql

    def seed(self) -> None:
        with self.connection.cursor(dictionary=True) as cursor:
            for statement in _schema_statements(use_mysql=self.use_mysql):
                cursor.execute(statement)
            cursor.executemany(
                "INSERT INTO users (id, name, email, password_hash, role) "
                "VALUES (%s, %s, %s, %s, %s)",
                [
                    (CUSTOMER_ID, "Taylor", "taylor@example.test", "unused", "customer"),
                    (OTHER_CUSTOMER_ID, "Morgan", "morgan@example.test", "unused", "customer"),
                    (ADMIN_ID, "Riley", "riley@example.test", "unused", "admin"),
                ],
            )
            cursor.executemany(
                "INSERT INTO menu_items (id, name, description, price, is_available) "
                "VALUES (%s, %s, %s, %s, %s)",
                [
                    (1, "Jasmine Milk Tea", "Floral black tea", Decimal("5.35"), True),
                    (2, "Matcha Milk Tea", "Matcha and milk", Decimal("6.10"), True),
                    (3, "Taro Milk Tea", "Taro and milk", Decimal("5.75"), False),
                ],
            )
            cursor.executemany(
                "INSERT INTO customizations (id, name, type, extra_price, is_available) "
                "VALUES (%s, %s, %s, %s, %s)",
                [
                    (1, "Regular", "size", Decimal("0.00"), True),
                    (2, "Large", "size", Decimal("0.65"), True),
                    (3, "Half Sweet", "sweetness", Decimal("0.00"), True),
                    (4, "Light Ice", "ice", Decimal("0.00"), True),
                    (5, "Boba", "topping", Decimal("0.35"), True),
                    (6, "Grass Jelly", "topping", Decimal("0.85"), False),
                    (7, "Coconut Jelly", "topping", Decimal("0.50"), True),
                    (8, "Pudding", "topping", Decimal("0.50"), True),
                    (9, "Lychee Jelly", "topping", Decimal("0.50"), True),
                    (10, "Cheese Foam", "topping", Decimal("0.50"), True),
                    (11, "Aloe", "topping", Decimal("0.50"), True),
                ],
            )
        self.connection.commit()

    def execute(self, statement: str, parameters: Parameters = ()) -> None:
        with self.connection.cursor(dictionary=True) as cursor:
            cursor.execute(statement, parameters)
        self.connection.commit()

    def order_counts(self) -> tuple[int, ...]:
        counts = []
        with self.connection.cursor(dictionary=True) as cursor:
            for table in self.order_tables:
                cursor.execute(f"SELECT COUNT(*) AS total FROM {table}")
                counts.append(cursor.fetchone()["total"])
        # End the MySQL consistent-read transaction before the next HTTP request.
        self.connection.commit()
        return tuple(counts)

    def reject_topping_inserts(self) -> None:
        trigger = (
            "CREATE TRIGGER reject_topping_insert "
            "BEFORE INSERT ON order_item_customizations FOR EACH ROW "
        )
        if self.use_mysql:
            # Make the row violate the schema check only when it contains boba.
            trigger += "SET NEW.price_at_order = IF(NEW.customization_id = 5, -1, NEW.price_at_order)"
        else:
            trigger += (
                "WHEN NEW.customization_id = 5 "
                "BEGIN SELECT RAISE(ABORT, 'Fixture insert failure'); END"
            )
        self.execute(trigger)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--mysql",
        action="store_true",
        help="Run API tests on the disposable MySQL 8.4 fixture at 127.0.0.1:3307.",
    )


@pytest.fixture
def database(
    pytestconfig: pytest.Config, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> Iterator[tuple[TestDatabase, dict[str, object]]]:
    if pytestconfig.getoption("--mysql"):
        # Connecting to the marker schema prevents accidental use of ordinary app databases.
        with connector.connect(**MYSQL_OPTIONS) as server:
            schema = "boba_test_" + uuid4().hex
            with server.cursor() as cursor:
                cursor.execute(f"CREATE DATABASE `{schema}`")
            try:
                options = {**MYSQL_OPTIONS, "database": schema}
                with connector.connect(**options) as connection:
                    db = TestDatabase(connection, use_mysql=True)
                    db.seed()
                    yield db, {
                        "DB_HOST": options["host"],
                        "DB_PORT": options["port"],
                        "DB_USER": options["user"],
                        "DB_PASSWORD": options["password"],
                        "DB_NAME": schema,
                    }
            finally:
                with server.cursor() as cursor:
                    cursor.execute(f"DROP DATABASE `{schema}`")
        return

    sqlite3.register_converter("DECIMAL", _decimal_from_sqlite)
    sqlite3.register_converter("TIMESTAMP", _timestamp_from_sqlite)
    path = tmp_path / "api.sqlite"

    def connect_sqlite(**kwargs: object) -> SQLiteConnection:
        assert kwargs["database"] == "sqlite_fixture"
        return SQLiteConnection(path)

    monkeypatch.setattr(connector, "connect", connect_sqlite)
    connection = SQLiteConnection(path)
    try:
        db = TestDatabase(connection, use_mysql=False)
        db.seed()
        yield db, {
            "DB_HOST": "fixture.invalid",
            "DB_PORT": 3307,
            "DB_USER": "fixture",
            "DB_PASSWORD": "unused",
            "DB_NAME": "sqlite_fixture",
        }
    finally:
        connection.close()


@pytest.fixture
def db(database: tuple[TestDatabase, dict[str, object]]) -> TestDatabase:
    return database[0]


@pytest.fixture
def app(
    database: tuple[TestDatabase, dict[str, object]], monkeypatch: pytest.MonkeyPatch,
) -> Flask:
    _, config = database
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    for key, value in config.items():
        monkeypatch.setenv(key, str(value))
    from app import create_app

    return create_app({"TESTING": True, "JWT_SECRET_KEY": "boba-api-test-key-" * 3, **config})


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


TokenFactory = Callable[[int, dict[str, object] | None], dict[str, str]]


@pytest.fixture
def token_headers(app: Flask) -> TokenFactory:
    def build(user_id: int, claims: dict[str, object] | None = None) -> dict[str, str]:
        with app.app_context():
            token = create_access_token(identity=str(user_id), additional_claims=claims)
        return {"Authorization": f"Bearer {token}"}
    return build


@pytest.fixture
def auth(token_headers: TokenFactory) -> dict[str, dict[str, str]]:
    return {role: token_headers(user_id, None) for role, user_id in USER_IDS.items()}
