from functools import wraps
from flask import request, jsonify, g, current_app
import jwt

# check if the user has a valid token
def token_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")

        if not header.startswith("Bearer "):
            return jsonify(error="Missing token"), 401

        token = header[7:]

        try:
            g.claims = jwt.decode(
                token,
                current_app.config["JWT_SECRET"],
                algorithms=["HS256"],
                options={"require": ["sub", "role", "exp"]}
            )
        except jwt.ExpiredSignatureError:
            return jsonify(error="Token has expired"), 401
        except jwt.InvalidTokenError:
            return jsonify(error="Invalid token"), 401

        return view(*args, **kwargs)

    return wrapper

# check if the user has the required role
def role_required(role):
    def decorator(view):
        @wraps(view)
        @token_required
        def wrapper(*args, **kwargs):
            if g.claims["role"] != role:
                return jsonify(error="Forbidden"), 403

            return view(*args, **kwargs)

        return wrapper

    return decorator