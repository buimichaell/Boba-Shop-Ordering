from flask import Flask
from app.config import Config
from app.db import get_db, close_db
from app.routes.auth import auth_bp
from app.routes.customizations import customizations_bp
from app.routes.menu import menu_bp
from app.routes.orders import orders_bp

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)

    # use a separate configuration for testing
    if test_config is not None:
        app.config.update(test_config)

    # close the database connection after each request
    app.teardown_appcontext(close_db)

    # check if the server is running
    @app.route("/api/v1/health", methods=["GET"])
    def health():
        return {"status": "ok"}, 200

    # check the database connection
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
    app.register_blueprint(auth_bp)
    app.register_blueprint(customizations_bp)
    app.register_blueprint(orders_bp)
    
    return app