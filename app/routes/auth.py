from flask import Blueprint, request, jsonify, g, current_app
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, timezone
from mysql.connector import IntegrityError
import jwt

from app.db import get_db
from app.utils.decorators import token_required

auth_bp = Blueprint("auth", __name__)

# generate a token after the user logs in
def make_token(user_id, role):
    payload = {
        "sub": str(user_id),
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=1)
    }

    return jwt.encode(
        payload,
        current_app.config["JWT_SECRET"],
        algorithm="HS256"
    )

# register a new customer
@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Invalid request body"), 400

    name = data.get("name")
    email = data.get("email")
    password = data.get("password")

    # validate the required fields
    if not all(isinstance(value, str) for value in
               [name, email, password]):
        return jsonify(error="Name, email and password are required"), 400

    name = name.strip()
    email = email.strip().lower()

    if not name or not email or not password:
        return jsonify(error="Name, email and password are required"), 400

    if len(name) > 100 or len(email) > 255:
        return jsonify(error="Name or email is too long"), 400

    if "@" not in email:
        return jsonify(error="Invalid email"), 400

    if len(password) < 8 or len(password) > 128:
        return jsonify(error="Password must be 8-128 characters"), 400

    # hash the password before storing it
    password_hash = generate_password_hash(password)

    db = get_db()
    cursor = db.cursor()

    try:
        cursor.execute(
            """
            INSERT INTO users (name, email, password_hash, role)
            VALUES (%s, %s, %s, %s)
            """,
            (name, email, password_hash, "customer")
        )

        user_id = cursor.lastrowid
        db.commit()

        return jsonify(
            message="Account created successfully",
            user_id=user_id
        ), 201

    except IntegrityError:
        db.rollback()
        return jsonify(error="Email already exists"), 409

    finally:
        cursor.close()

# log in an existing user
@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Invalid request body"), 400

    email = data.get("email")
    password = data.get("password")

    if not isinstance(email, str) or not isinstance(password, str):
        return jsonify(error="Email and password are required"), 400

    if not email.strip() or not password:
        return jsonify(error="Email and password are required"), 400

    if len(email) > 255 or len(password) > 128:
        return jsonify(error="Invalid email or password"), 401

    db = get_db()
    cursor = db.cursor(dictionary=True)

    try:
        # find the user by email
        cursor.execute(
            "SELECT * FROM users WHERE email = %s",
            (email.strip().lower(),)
        )

        user = cursor.fetchone()

        # check if the email and password are valid
        if not user or not check_password_hash(
            user["password_hash"], password
        ):
            return jsonify(error="Invalid email or password"), 401

        token = make_token(user["id"], user["role"])

        return jsonify(
            message="Login successful",
            token=token,
            user_id=user["id"],
            role=user["role"]
        ), 200

    finally:
        cursor.close()

# get the logged in user's information
@auth_bp.route("/me", methods=["GET"])
@token_required
def get_me():
    db = get_db()
    cursor = db.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT id, name, email, role
            FROM users
            WHERE id = %s
            """,
            (int(g.claims["sub"]),)
        )

        user = cursor.fetchone()

        if not user:
            return jsonify(error="User not found"), 404

        return jsonify(user), 200

    finally:
        cursor.close()