from flask import Flask

def create_app():
    app = Flask(__name__)

    # check if the server is running
    @app.route("/api/v1/health", methods=["GET"])
    def health():
        return {"status": "ok"}, 200

    return app