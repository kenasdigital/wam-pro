
import re
import secrets

from flask import (
    Blueprint, render_template, request, session,
    redirect, url_for, flash
)
from flask_login import (
    login_user, logout_user, login_required, current_user
)
from sqlalchemy import select

from app import db, limiter
from app.models import Tenant, User

auth = Blueprint("auth", __name__)


def make_slug(company_name):
    slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        company_name.lower()
    ).strip("-")

    return f"{slug}-{secrets.token_hex(3)}"


@auth.route("/register", methods=["GET", "POST"])
@limiter.limit("3 per hour", methods=["POST"])
def register():

    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":

        company = request.form.get(
            "company_name", ""
        ).strip()

        name = request.form.get(
            "name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if not all([company, name, email, password, confirm]):
            flash("Semua kolom wajib diisi.", "danger")
            return redirect(url_for("auth.register"))

        if len(company) > 150:
            flash("Nama perusahaan maksimal 150 karakter.", "danger")
            return redirect(url_for("auth.register"))

        if len(name) > 120:
            flash("Nama pengguna maksimal 120 karakter.", "danger")
            return redirect(url_for("auth.register"))

        if len(email) > 150:
            flash("Email maksimal 150 karakter.", "danger")
            return redirect(url_for("auth.register"))

        if len(password) > 128:
            flash("Password maksimal 128 karakter.", "danger")
            return redirect(url_for("auth.register"))

        if len(password) < 10:
            flash("Password minimal 10 karakter.", "danger")
            return redirect(url_for("auth.register"))

        if password != confirm:
            flash("Konfirmasi password tidak cocok.", "danger")
            return redirect(url_for("auth.register"))

        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Format email tidak valid.", "danger")
            return redirect(url_for("auth.register"))

        if db.session.scalar(
            select(User).where(User.email == email)
        ):
            flash("Email sudah terdaftar.", "danger")
            return redirect(url_for("auth.register"))

        try:
            tenant = Tenant(
                company_name=company,
                slug=make_slug(company),
                email=email,
                plan="starter",
                status="active"
            )

            user = User(
                tenant=tenant,
                name=name,
                email=email,
                role="owner",
                status="active"
            )

            user.set_password(password)

            db.session.add(tenant)
            db.session.add(user)
            db.session.commit()

            flash(
                "Registrasi berhasil. Silakan login.",
                "success"
            )

            return redirect(url_for("auth.login"))

        except Exception:
            db.session.rollback()
            flash(
                "Registrasi gagal. Silakan periksa data.",
                "danger"
            )

    return render_template("register.html")


@auth.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per 15 minutes", methods=["POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get("password", "")

        user = db.session.scalar(
            select(User).where(User.email == email)
        )

        if (
            user
            and user.check_password(password)
            and user.status == "active"
        ):

            if user.tenant_id is None and user.role != "super_admin":
                flash("Akun belum terhubung dengan perusahaan.", "danger")
                return redirect(url_for("auth.login"))

            if user.role == "super_admin" and user.tenant_id is not None:
                flash("Konfigurasi akun administrator tidak valid.", "danger")
                return redirect(url_for("auth.login"))

            if user.tenant_id is not None:
                if (
                    not user.tenant
                    or user.tenant.status != "active"
                ):
                    flash("Akun perusahaan tidak aktif.", "danger")
                    return redirect(url_for("auth.login"))

            session.clear()
            session.permanent = True
            login_user(user)

            flash("Login berhasil.", "success")
            return redirect(url_for("index"))

        flash("Email atau password salah.", "danger")

    return render_template("login.html")


@auth.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()

    flash("Anda berhasil logout.", "success")

    return redirect(url_for("auth.login"))
