import os

from flask import Flask
from app.config import CONFIGS
from app.db import get_db, close_db
from app.routes.menu import menu_bp
from app.routes.orders import orders_bp
from app.errors import register_error_handlers


def create_app(test_config=None, config_name=None):
    """Create and configure a Flask application instance."""

    app = Flask(__name__)

    # Use the explicitly requested configuration first.
    # Otherwise, read APP_ENV from the environment.
    environment = config_name or os.getenv(
        "APP_ENV", "production"
    )

    # Reject unsupported environment names.
    if environment not in CONFIGS:
        raise ValueError(
            f"Invalid application environment: {environment}"
        )

    # Load the appropriate configuration class.
    app.config.from_object(CONFIGS[environment])

    # Allow automated tests to override specific settings.
    if test_config is not None:
        app.config.update(test_config)

    # Prevent testing against the development database.
    if app.config["TESTING"]:
        if not app.config["DB_NAME"]:
            raise ValueError("A test database name is required.")

        if app.config["DB_NAME"] == os.getenv("DB_NAME"):
            raise ValueError(
                "Testing must use a separate database."
            )

    # Close the database connection when the application
    # context ends.
    app.teardown_appcontext(close_db)

    # Register centralized JSON error handling.
    register_error_handlers(app)

    # Check whether the Flask server is running.
    @app.route("/api/v1/health", methods=["GET"])
    def health():
        return {"status": "ok"}, 200

    # Check whether the database connection works.
    @app.route("/api/v1/db-test", methods=["GET"])
    def db_test():
        db = get_db()
        cursor = db.cursor(dictionary=True)

        try:
            cursor.execute("SELECT * FROM menu_items")
            drinks = cursor.fetchall()
            return {"data": drinks}, 200
        finally:
            cursor.close()

    app.register_blueprint(menu_bp)
    app.register_blueprint(orders_bp)
    
    return app