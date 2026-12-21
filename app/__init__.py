import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

from .config import BaseConfig, DevelopmentConfig, TestingConfig, ProductionConfig

db = SQLAlchemy()
migrate = Migrate()

# Import models so SQLAlchemy knows about them
from .models import User, SoundAsset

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

    # Register local-only CLI commands (not exposed over HTTP)
    from .cli import register_cli
    register_cli(app)

    return app
