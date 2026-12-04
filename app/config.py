import os
from dotenv import load_dotenv

# Load environment variables from the local .env file.
load_dotenv()


class BaseConfig:
    """Shared configuration for all application environments."""

    # Use safe defaults for debugging and testing.
    DEBUG = False
    TESTING = False

    # Database credentials are loaded from environment variables.
    DB_HOST = os.getenv("DB_HOST")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_USER = os.getenv("DB_USER")
    DB_PASSWORD = os.getenv("DB_PASSWORD")
    DB_NAME = os.getenv("DB_NAME")


class DevConfig(BaseConfig):
    """Configuration for local development."""

    # Enable debugging during local development.
    DEBUG = True


class TestConfig(BaseConfig):
    """Configuration for automated testing."""

    TESTING = True

    # Require separate database settings so tests do not
    # accidentally modify the development database.
    DB_HOST = os.getenv("TEST_DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("TEST_DB_PORT", "3306"))
    DB_USER = os.getenv("TEST_DB_USER")
    DB_PASSWORD = os.getenv("TEST_DB_PASSWORD")
    DB_NAME = os.getenv("TEST_DB_NAME", "boba_shop_test")


class ProdConfig(BaseConfig):
    """Configuration for production deployment."""

    # Never enable Flask's interactive debugger in production.
    DEBUG = False


# Map environment names to their configuration classes.
CONFIGS = {
    "development": DevConfig,
    "testing": TestConfig,
    "production": ProdConfig,
}