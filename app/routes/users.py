from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, abort
)
from flask_login import login_required, current_user
from sqlalchemy import select

from app import db
from app.models import User
from app.plan_limits import check_plan_limit

users = Blueprint("users", __name__)


def check_manager():
    if current_user.tenant_id is None:
        abort(403)

    if current_user.role not in ("owner", "admin"):
        abort(403)


def get_member(user_id):
    check_manager()

    member = db.session.scalar(
        select(User).where(
            User.id == user_id,
            User.tenant_id == current_user.tenant_id
        )
    )

    if member is None:
        abort(404)

    if member.role == "owner":
        abort(403)

    if current_user.role == "admin" and member.role == "admin":
        abort(403)

    return member


@users.route("/team")
@login_required
def index():
    check_manager()

    members = User.query.filter_by(
        tenant_id=current_user.tenant_id
    ).order_by(User.id.asc()).all()

    return render_template("users.html", members=members)


@users.route("/team/new", methods=["GET", "POST"])
@login_required
def create():
    check_manager()

    if request.method == "POST":
        allowed, message = check_plan_limit(
            current_user.tenant_id, "users"
        )
        if not allowed:
            flash(message, "warning")
            return redirect(url_for("users.index"))

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "sales")

        if not name or not email or not password:
            flash("Semua kolom wajib diisi.", "danger")
            return redirect(url_for("users.create"))

        if len(password) < 10:
            flash("Password minimal 10 karakter.", "danger")
            return redirect(url_for("users.create"))

        if role not in ("sales", "viewer", "admin"):
            abort(400)

        if role == "admin" and current_user.role != "owner":
            abort(403)

        if db.session.scalar(
            select(User).where(User.email == email)
        ):
            flash("Email sudah digunakan.", "danger")
            return redirect(url_for("users.create"))

        member = User(
            tenant_id=current_user.tenant_id,
            name=name,
            email=email,
            role=role,
            status="active"
        )
        member.set_password(password)

        db.session.add(member)
        db.session.commit()

        flash("Anggota berhasil ditambahkan.", "success")
        return redirect(url_for("users.index"))

    return render_template(
        "user_form.html",
        member=None,
        page_title="Tambah Anggota"
    )


@users.route("/team/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
def edit(user_id):
    member = get_member(user_id)

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", member.role)

        if not name or not email:
            flash("Nama dan email wajib diisi.", "danger")
            return redirect(url_for("users.edit", user_id=member.id))

        if role not in ("admin", "sales", "viewer"):
            abort(400)

        if current_user.role != "owner" and role == "admin":
            abort(403)

        if member.id == current_user.id and role != member.role:
            abort(403)

        existing = db.session.scalar(
            select(User).where(
                User.email == email,
                User.id != member.id
            )
        )

        if existing:
            flash("Email sudah digunakan anggota lain.", "danger")
            return redirect(url_for("users.edit", user_id=member.id))

        if password and len(password) < 10:
            flash("Password baru minimal 10 karakter.", "danger")
            return redirect(url_for("users.edit", user_id=member.id))

        member.name = name
        member.email = email
        member.role = role

        if password:
            member.set_password(password)

        db.session.commit()

        flash("Data anggota berhasil diperbarui.", "success")
        return redirect(url_for("users.index"))

    return render_template(
        "user_form.html",
        member=member,
        page_title="Edit Anggota"
    )


@users.route("/team/<int:user_id>/status", methods=["POST"])
@login_required
def toggle_status(user_id):
    member = get_member(user_id)

    if member.id == current_user.id:
        flash("Anda tidak dapat menonaktifkan akun sendiri.", "danger")
        return redirect(url_for("users.index"))

    member.status = (
        "inactive" if member.status == "active" else "active"
    )

    db.session.commit()

    flash("Status anggota berhasil diperbarui.", "success")
    return redirect(url_for("users.index"))
