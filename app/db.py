import mysql.connector
from flask import current_app, g

# connect to the database
def get_db():
    if "db" not in g:
        g.db = mysql.connector.connect(
            host=current_app.config["DB_HOST"],
            port=current_app.config["DB_PORT"],
            user=current_app.config["DB_USER"],
            password=current_app.config["DB_PASSWORD"],
            database=current_app.config["DB_NAME"]
        )

    return g.db

# close the database connection
def close_db(error=None):
    db = g.pop("db", None)

    if db is not None:
        db.close()