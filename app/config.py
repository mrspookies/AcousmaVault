import os
from dotenv import load_dotenv

# Load .env file for local development
load_dotenv()


class BaseConfig:
    """Base configuration with shared settings."""
    DEBUG = False
    TESTING = False
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # JWT settings - single authoritative env var
    JWT_SECRET_KEY = os.getenv('JWT_SECRET', 'dev-secret-must-change')
    # Token lifetime in seconds (used by JWT issuance)
    JWT_ACCESS_TOKEN_LIFETIME_SECONDS = 3600  # 1 hour for production
    INTERNAL_SERVICE_TOKEN = os.getenv('INTERNAL_SERVICE_TOKEN', 'dev-internal-token')


class DevelopmentConfig(BaseConfig):
    """Development-specific configuration."""
    ENV = 'development'
    DEBUG = True
    # Database URI from env, with dev fallback
    SQLALCHEMY_DATABASE_URI = os.getenv(
        'DATABASE_URL', 'sqlite:///dev.db'
    )


class TestingConfig(BaseConfig):
    """Testing-specific configuration."""
    ENV = 'testing'
    TESTING = True
    # In-memory SQLite for tests
    SQLALCHEMY_DATABASE_URI = os.getenv(
        'TEST_DATABASE_URL', 'sqlite:///:memory:'
    )
    WTF_CSRF_ENABLED = False


class ProductionConfig(BaseConfig):
    """Production-specific configuration."""
    ENV = 'production'
    # Production DATABASE_URL env var - fallback to prod.db if not set
    SQLALCHEMY_DATABASE_URI = os.getenv(
        'DATABASE_URL', 'sqlite:///prod.db'
    )