"""Create a customer/admin demo account and JWT locally, not via HTTP.

For development demonstrations until the team's registration/login routes exist.
Run from the repository root: python scripts/demo_token.py --role customer
"""
import argparse
from pathlib import Path
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flask_jwt_extended import create_access_token
from werkzeug.security import generate_password_hash

from app import create_app
from app.db import get_db


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=["customer", "admin"], default="customer")
    args = parser.parse_args()
    app = create_app(config_name="development")
    if not app.config.get("JWT_SECRET_KEY") or len(app.config["JWT_SECRET_KEY"]) < 32:
        parser.error("Configure a random JWT_SECRET_KEY of at least 32 characters in .env.")
    with app.app_context():
        db = get_db()
        try:
            with db.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, %s)",
                    ("Local demo " + args.role, "demo-" + secrets.token_hex(8) + "@example.test",
                     generate_password_hash(secrets.token_urlsafe(32)), args.role),
                )
                user_id = cursor.lastrowid
            db.commit()
        except Exception:
            db.rollback()
            raise
        # Stdout contains only the token so PowerShell/bash can capture it.
        print(create_access_token(identity=str(user_id)))


if __name__ == "__main__":
    main()
