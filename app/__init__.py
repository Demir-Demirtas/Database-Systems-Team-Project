"""Application factory for the Local Event Discovery & Ticketing Platform."""
from flask import Flask, render_template

from .config import Config
from . import db


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)

    # Blueprints: one per module / team member
    from .main.routes import bp as main_bp
    from .auth.routes import bp as auth_bp          # Demir Demirtaş
    from .admin.routes import bp as admin_bp        # Ufuk Talha Can Güngör
    from .events.routes import bp as events_bp      # Mustafa Kerem Erten
    from .tickets.routes import bp as tickets_bp    # Salih Yiğit Dönmez
    from .social.routes import bp as social_bp      # Bünyamin Tokdemir

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(events_bp, url_prefix="/events")
    app.register_blueprint(tickets_bp, url_prefix="/tickets")
    app.register_blueprint(social_bp, url_prefix="/social")

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_e):
        # a plain page instead of a stack trace; the error itself is still written to the log
        return render_template("errors/500.html"), 500

    return app
