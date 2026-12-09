import sqlite3
from flask import Flask, render_template, flash, redirect, url_for, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_required, current_user, logout_user
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from config import Config
from sqlalchemy import event
from sqlalchemy.engine import Engine

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def set_sqlite_foreign_keys(dbapi_connection, connection_record):
    """Aktifkan pemeriksaan foreign key untuk setiap koneksi SQLite."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


login_manager = LoginManager()
csrf = CSRFProtect()
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri="memory://"
)
migrate = Migrate()


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    @app.before_request
    def enforce_account_status():
        """Hentikan sesi jika akun atau perusahaan sudah tidak aktif."""
        if not current_user.is_authenticated:
            return None

        from app.models import Tenant

        invalid_session = current_user.status != "active"

        if current_user.role == "super_admin":
            invalid_session = invalid_session or current_user.tenant_id is not None
        elif current_user.tenant_id is None:
            invalid_session = True
        else:
            tenant = db.session.get(Tenant, current_user.tenant_id)
            invalid_session = invalid_session or (
                tenant is None or tenant.status != "active"
            )

        if invalid_session:
            logout_user()
            flash(
                "Sesi dihentikan karena akun atau perusahaan tidak aktif.",
                "danger"
            )
            return redirect(url_for("auth.login"))

        return None


    login_manager.login_view = "auth.login"
    login_manager.login_message = "Silakan login terlebih dahulu."

    from app.routes.auth import auth
    from app.routes.customers import customers
    from app.routes.campaigns import campaigns
    from app.routes.whatsapp import whatsapp
    from app.routes.fonnte import fonnte
    from app.routes.users import users
    from app.routes.superadmin import superadmin
    from app.routes.automation import automation

    app.register_blueprint(auth)
    app.register_blueprint(customers)
    app.register_blueprint(campaigns)
    app.register_blueprint(whatsapp)
    app.register_blueprint(fonnte)
    app.register_blueprint(users)
    app.register_blueprint(superadmin)
    app.register_blueprint(automation)

    @app.route("/")
    @login_required
    def index():
        if current_user.tenant_id is None:
            if current_user.role == "super_admin":
                return redirect(url_for("superadmin.index"))
            abort(403)

        if current_user.role == "super_admin":
            abort(403)

        from app.models import Customer, Campaign, CampaignRecipient

        tenant_id = current_user.tenant_id

        customer_count = Customer.query.filter_by(
            tenant_id=tenant_id
        ).count()

        campaign_count = Campaign.query.filter_by(
            tenant_id=tenant_id
        ).count()

        sent_count = CampaignRecipient.query.filter_by(
            tenant_id=tenant_id,
            status="sent"
        ).count()

        eligible_count = Customer.query.filter_by(
            tenant_id=tenant_id,
            consent_status="yes",
            opted_out=False
        ).count()

        return render_template(
            "dashboard.html",
            customer_count=customer_count,
            campaign_count=campaign_count,
            sent_count=sent_count,
            eligible_count=eligible_count,
            user=current_user
        )

    @app.route("/analytics")
    @login_required
    def analytics_page():
        if current_user.tenant_id is None:
            return "Akses khusus perusahaan.", 403

        from app.models import Customer, Campaign, CampaignRecipient

        tenant_id = current_user.tenant_id

        total_customers = Customer.query.filter_by(
            tenant_id=tenant_id
        ).count()

        total_campaigns = Campaign.query.filter_by(
            tenant_id=tenant_id
        ).count()

        sent_count = CampaignRecipient.query.filter_by(
            tenant_id=tenant_id,
            status="sent"
        ).count()

        pending_count = CampaignRecipient.query.filter_by(
            tenant_id=tenant_id,
            status="pending"
        ).count()

        opened_count = CampaignRecipient.query.filter_by(
            tenant_id=tenant_id,
            status="opened"
        ).count()

        skipped_count = CampaignRecipient.query.filter_by(
            tenant_id=tenant_id,
            status="skipped"
        ).count()

        eligible_count = Customer.query.filter_by(
            tenant_id=tenant_id,
            consent_status="yes",
            opted_out=False
        ).count()

        return render_template(
            "analytics.html",
            total_customers=total_customers,
            total_campaigns=total_campaigns,
            sent_count=sent_count,
            pending_count=pending_count,
            opened_count=opened_count,
            skipped_count=skipped_count,
            eligible_count=eligible_count
        )

    @app.route("/modules/<module>")
    @login_required
    def module_page(module):
        if current_user.tenant_id is None:
            return "Akses khusus perusahaan.", 403

        modules = {
            "campaign": {
                "title": "WhatsApp Campaign",
                "description": "Kelola kampanye WhatsApp.",
                "status": "Dalam pengembangan"
            },
            "whatsapp": {
                "title": "WhatsApp Integration",
                "description": "Pengaturan WhatsApp Cloud API.",
                "status": "Dalam pengembangan"
            },
            "automation": {
                "title": "Automation Center",
                "description": "Kelola jadwal follow-up CRM dan aktivitas sales.",
                "status": "Aktif"
            },
            "analytics": {
                "title": "Analytics",
                "description": "Laporan pelanggan dan campaign.",
                "status": "Dalam pengembangan"
            },
            "users": {
                "title": "User Management",
                "description": "Kelola anggota tim.",
                "status": "Dalam pengembangan"
            }
        }

        selected = modules.get(module)

        if selected is None:
            return "Halaman tidak ditemukan.", 404

        return render_template("module.html", module=selected)

    @login_manager.user_loader
    def load_user(user_id):
        from app.models import User

        try:
            return db.session.get(User, int(user_id))
        except (ValueError, TypeError):
            return None

    with app.app_context():
        from app.models import (
            Tenant, User, Customer, Campaign,
            WhatsAppConnection, FonnteConnection, Subscription, BillingInvoice
        )
        db.create_all()

    return app
