from flask import current_app, jsonify
from werkzeug.exceptions import HTTPException


class APIError(Exception):
    """Represent an application-specific REST API error."""

    def __init__(
        self,
        code,
        message,
        status_code=400,
        details=None
    ):
        super().__init__(message)

        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details if details is not None else {}


def error_response(code, message, status_code, details=None):
    """Build a consistent JSON error response."""

    return jsonify({
        "code": code,
        "message": message,
        "details": details if details is not None else {}
    }), status_code


def register_error_handlers(app):
    """Register centralized error handlers with Flask."""

    # Handle errors explicitly raised by our application.
    @app.errorhandler(APIError)
    def handle_api_error(error):
        return error_response(
            code=error.code,
            message=error.message,
            status_code=error.status_code,
            details=error.details
        )

    # Handle standard HTTP errors raised by Flask.
    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        response = error.get_response()

        # Preserve existing HTTP headers, such as Allow
        # in a 405 Method Not Allowed response.
        response.data = current_app.json.dumps({
            "code": error.name.upper().replace(" ", "_"),
            "message": error.description,
            "details": {}
        })

        response.content_type = "application/json"

        return response

    # Return a safe response for unexpected internal errors.
    @app.errorhandler(500)
    def handle_internal_error(error):
        return error_response(
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected server error occurred.",
            status_code=500
        )