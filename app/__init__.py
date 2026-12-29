"""AgriTech Flask application factory, context processors, error handlers, and CLI commands."""

from __future__ import annotations

import os
import threading
from pathlib import Path

os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT", "1")

import click
from dotenv import load_dotenv
from flask import Flask, g, jsonify, render_template, request, session

from app.auth.decorators import load_current_user
from app.config import CONFIG_BY_NAME
from app.extensions import csrf, db, limiter, migrate
from app.i18n import get_current_language, translate
from app.models import Notification, User
from app.services.copilot import ensure_starter_knowledge_articles
from app.services.security import hash_password, normalize_email
from app.services.treatment_kb import ensure_starter_disease_kb


def create_app(config_name: str | None = None) -> Flask:
    load_dotenv()
    default_env = "production" if os.getenv("VERCEL_ENV") == "production" else "development"
    env_name = config_name or os.getenv("FLASK_ENV", default_env)
    cfg_class = CONFIG_BY_NAME.get(env_name, CONFIG_BY_NAME["development"])

    instance_path = "/tmp/instance" if os.getenv("VERCEL") else None
    package_dir = Path(__file__).resolve().parent
    app = Flask(
        __name__,
        instance_relative_config=True,
        instance_path=instance_path,
        template_folder=str(package_dir / "templates"),
        static_folder=str(package_dir / "static"),
    )
    app.config.from_object(cfg_class)

    try:
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)

    _db_init_lock = threading.Lock()
    _db_init_done = False

    def _ensure_vercel_db_ready() -> None:
        nonlocal _db_init_done
        if _db_init_done or not os.getenv("VERCEL") or env_name == "testing":
            return
        with _db_init_lock:
            if _db_init_done:
                return
            from sqlalchemy import inspect

            insp = inspect(db.engine)
            if not insp.has_table("users"):
                db.create_all()
                ensure_starter_disease_kb()
                ensure_starter_knowledge_articles()
            elif not insp.has_table("shop_inventories") or not insp.has_table("stock_history") or not insp.has_table("disease_risk_alerts"):
                db.create_all()
            _db_init_done = True

    from app.auth.routes import auth_bp
    from app.routes.admin import admin_bp
    from app.routes.buyer import buyer_bp
    from app.routes.farmer import farmer_bp
    from app.routes.notifications import notifications_bp
    from app.routes.public import public_bp
    from app.routes.shop import shop_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(farmer_bp)
    app.register_blueprint(buyer_bp)
    app.register_blueprint(shop_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(notifications_bp)

    @app.before_request
    def _before_request() -> None:
        _ensure_vercel_db_ready()
        load_current_user()

    @app.context_processor
    def _inject_template_globals() -> dict:
        user = getattr(g, "current_user", None)
        lang = get_current_language()
        theme = session.get("theme", "light")
        if user and user.preferred_theme in app.config["SUPPORTED_THEMES"]:
            theme = user.preferred_theme
        unread_count = Notification.query.filter_by(user_id=user.id, is_read=False).count() if user else 0
        return {
            "t": translate,
            "current_user": user,
            "current_lang": lang,
            "current_theme": theme,
            "unread_notification_count": unread_count,
        }

    @app.errorhandler(403)
    def _forbidden(_err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def _not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def _payload_too_large(_err):
        if request.accept_mimetypes.best == "application/json":
            return jsonify({"error": "Uploaded file exceeds maximum allowed size."}), 413
        return render_template("errors/413.html"), 413

    @app.errorhandler(500)
    def _server_error(_err):
        db.session.rollback()
        if request.accept_mimetypes.best == "application/json":
            return jsonify({"error": "Unexpected internal server error."}), 500
        return render_template("errors/500.html"), 500

    _register_cli_commands(app)
    return app


def _register_cli_commands(app: Flask) -> None:
    @app.cli.command("init-db")
    def init_db_command() -> None:
        db.create_all()
        ensure_starter_disease_kb()
        ensure_starter_knowledge_articles()
        click.echo("AgriTech database initialized and starter knowledge bases ensured.")

    @app.cli.command("create-admin")
    @click.option("--name", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin_command(name: str, email: str, password: str) -> None:
        clean_email = normalize_email(email)
        if not clean_email:
            raise click.ClickException("Valid email is required.")
        if User.query.filter_by(email=clean_email).first():
            raise click.ClickException("An account with this email already exists.")
        if len(password) < 8:
            raise click.ClickException("Password must be at least 8 characters.")
        admin = User(
            role="admin",
            full_name=name.strip(),
            email=clean_email,
            password_hash=hash_password(password),
            status="active",
            district="Gandhinagar",
        )
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Admin account created for {clean_email}.")

