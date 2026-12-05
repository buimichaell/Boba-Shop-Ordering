from __future__ import annotations

import re

from flask import Blueprint, Response, abort, current_app, jsonify
from flask_jwt_extended import create_access_token
from mysql.connector import Error, IntegrityError
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import get_db
from app.routes.menu import _database_error, _error_response, _http_error, _json_body, _transaction


auth_bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")
auth_bp.register_error_handler(HTTPException, _http_error)
auth_bp.register_error_handler(Error, _database_error)

EMAIL_LOCAL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_\x60{|}~-]{1,64}")
DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def _email_address(value: object) -> str:
    if not isinstance(value, str):
        abort(400, description="Enter a valid email address.")
    email = value.strip().lower()
    if len(email) > 254:
        abort(400, description="Enter a valid email address.")
    local, _, domain = email.partition("@")
    labels = domain.split(".")
    if (
        not EMAIL_LOCAL.fullmatch(local)
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
        or len(labels) < 2
        or any(not DOMAIN_LABEL.fullmatch(label) for label in labels)
    ):
        abort(400, description="Enter a valid email address.")
    return email


def _utf8_text(value: object, field: str, minimum: int, maximum: int) -> str:
    if not isinstance(value, str) or not minimum <= len(value) <= maximum:
        abort(400, description=f"{field} must contain {minimum}–{maximum} characters.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        abort(400, description=f"{field} must be valid Unicode text.")
    return value


def _password_matches(stored_hash: str, password: str) -> bool:
    try:
        return check_password_hash(stored_hash, password)
    except ValueError:
        return False


@auth_bp.post("/register")
def register() -> tuple[Response, int]:
    fields = {"name", "email", "password"}
    body = _json_body(fields, fields)
    raw_name = body["name"]
    name = _utf8_text(raw_name.strip() if isinstance(raw_name, str) else raw_name, "name", 1, 100)
    email = _email_address(body["email"])
    password = _utf8_text(body["password"], "password", 8, 128)
    password_hash = generate_password_hash(password)

    try:
        with _transaction() as cursor:
            cursor.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, 'customer')",
                (name, email, password_hash),
            )
            user_id = cursor.lastrowid
    except IntegrityError as error:
        if error.errno == 1062:
            abort(409, description="An account with that email already exists.")
        raise

    return jsonify(data={"id": user_id, "name": name, "email": email, "role": "customer"}), 201


@auth_bp.post("/login")
def login() -> Response | tuple[Response, int]:
    fields = {"email", "password"}
    body = _json_body(fields, fields)
    email = _email_address(body["email"])
    password = _utf8_text(body["password"], "password", 1, 128)

    config = current_app.config
    if config.get("JWT_ALGORITHM", "HS256").startswith("HS"):
        signing_key = config.get("JWT_SECRET_KEY") or config.get("SECRET_KEY")
    else:
        signing_key = config.get("JWT_PRIVATE_KEY")
    if not signing_key:
        abort(503, description="An access token signing key is required to sign in.")

    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute(
            "SELECT id, name, email, role, password_hash FROM users WHERE email = %s",
            (email,),
        )
        user = cursor.fetchone()
    if user is None or not _password_matches(user.pop("password_hash"), password):
        return _error_response(401, "The email or password is incorrect.", "unauthorized")

    access_token = create_access_token(identity=str(user["id"]))
    response = jsonify(data={"access_token": access_token, "user": user})
    response.headers["Cache-Control"] = "no-store"
    return response
