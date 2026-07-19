from flask import Flask
from markupsafe import Markup, escape
from config import Config
from app.extensions import db, login_manager
from app.models import User
from app.routes import auth_bp, main_bp, admin_bp, api_bp
from app.calendar_routes import calendar_bp, api_calendar_bp
from app.cli import register_cli_commands


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)

    # Register Flask-Login user loader
    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Custom Jinja2 filters
    @app.template_filter('nl2br')
    def nl2br_filter(value):
        """Convert newlines in text to <br> HTML tags (safely escaped)."""
        if value is None:
            return ''
        escaped = escape(value)
        return Markup(escaped.replace('\n', Markup('<br>\n')))

    # Register blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(calendar_bp)
    app.register_blueprint(api_calendar_bp)

    # Register CLI commands
    register_cli_commands(app)

    return app

