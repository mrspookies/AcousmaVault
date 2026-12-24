import os
from flask import Flask, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

from .config import BaseConfig, DevelopmentConfig, TestingConfig, ProductionConfig

db = SQLAlchemy()
migrate = Migrate()

# Import models so SQLAlchemy knows about them
from .models import User, SoundAsset

ERROR_HANDLERS = {
    400: ('BAD_REQUEST', 'Bad request'),
    401: ('AUTHENTICATION_ERROR', 'Authentication required'),
    403: ('FORBIDDEN', 'Forbidden'),
    404: ('NOT_FOUND', 'Resource not found'),
    405: ('METHOD_NOT_ALLOWED', 'Method not allowed'),
    500: ('INTERNAL_SERVER_ERROR', 'An unexpected error occurred'),
}

def register_error_handlers(app):
    """Return every HTTP error as the standard {'code', 'message'} JSON envelope."""
    def make_handler(status_code, code, message):
        def handler(error):
            if status_code == 500:
                app.logger.error('Unhandled server error: %s', error)
            response = jsonify({'code': code, 'message': message})
            response.status_code = status_code
            if status_code == 405 and getattr(error, 'valid_methods', None):
                response.headers['Allow'] = ', '.join(error.valid_methods)
            return response
        handler.__name__ = f'handle_error_{status_code}'
        return handler

    for status_code, (code, message) in ERROR_HANDLERS.items():
        app.register_error_handler(status_code, make_handler(status_code, code, message))

def create_app(config_name=None):
    app = Flask(__name__)

    # Select config class based on environment variable
    config_name = config_name or os.environ.get('FLASK_ENV', 'development')
    if config_name == 'testing':
        config_class = TestingConfig
    elif config_name == 'production':
        config_class = ProductionConfig
    else:
        config_class = DevelopmentConfig

    app.config.from_object(config_class)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)

    # Register blueprints
    from .routes import main_bp
    app.register_blueprint(main_bp)

    # App-wide JSON error handlers (400/401/403/404/405/500)
    register_error_handlers(app)

    # Register local-only CLI commands (not exposed over HTTP)
    from .cli import register_cli
    register_cli(app)

    return app
