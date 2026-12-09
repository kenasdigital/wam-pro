import requests

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import login_required, current_user

from app import db, limiter
from app.models import FonnteConnection, utcnow
from app.security import encrypt_secret, decrypt_secret

fonnte = Blueprint("fonnte", __name__)

ALLOWED_ROLES = ("owner", "admin")
DEVICE_URL = "https://api.fonnte.com/device"


def check_access():
    if current_user.tenant_id is None:
        abort(403)
    if current_user.role not in ALLOWED_ROLES:
        abort(403)


def get_connection():
    return FonnteConnection.query.filter_by(
        tenant_id=current_user.tenant_id
    ).first()


@fonnte.route("/fonnte/settings", methods=["GET", "POST"])
@login_required
def settings():
    check_access()
    connection = get_connection()

    if request.method == "POST":
        token = request.form.get("api_token", "").strip()

        if token and not 8 <= len(token) <= 4096:
            flash("Panjang token tidak valid.", "danger")
            return redirect(url_for("fonnte.settings"))

        if connection is None and not token:
            flash("Token Fonnte wajib diisi untuk koneksi pertama.", "danger")
            return redirect(url_for("fonnte.settings"))

        if connection is None:
            connection = FonnteConnection(
                tenant_id=current_user.tenant_id,
                encrypted_token=encrypt_secret(token),
                connection_status="not_tested"
            )
            db.session.add(connection)
        elif token:
            connection.encrypted_token = encrypt_secret(token)
            connection.connection_status = "not_tested"
            connection.device = None
            connection.device_status = None
            connection.device_name = None
            connection.quota = None
            connection.last_test_at = None

        db.session.commit()
        flash("Pengaturan Fonnte berhasil disimpan.", "success")
        return redirect(url_for("fonnte.settings"))

    return render_template(
        "fonnte_settings.html",
        connection=connection
    )


@fonnte.route("/fonnte/test", methods=["POST"])
@login_required
@limiter.limit("3 per 15 minutes")
def test_connection():
    check_access()
    connection = get_connection()

    if connection is None:
        flash("Simpan token Fonnte terlebih dahulu.", "warning")
        return redirect(url_for("fonnte.settings"))

    try:
        token = decrypt_secret(connection.encrypted_token)

        response = requests.post(
            DEVICE_URL,
            headers={"Authorization": token},
            timeout=(5, 20)
        )

        try:
            data = response.json()
        except ValueError:
            data = {}

        if not response.ok or data.get("status") is not True:
            connection.connection_status = "invalid"
            db.session.commit()
            flash("Token Fonnte tidak valid atau permintaan ditolak.", "danger")
            return redirect(url_for("fonnte.settings"))

        device_status = str(data.get("device_status", "")).lower()
        connection.device = str(data.get("device", ""))[:100] or None
        connection.device_status = device_status[:30] or None
        connection.device_name = str(data.get("name", ""))[:150] or None
        connection.quota = str(data.get("quota", ""))[:50] or None
        connection.connection_status = (
            "connected" if device_status == "connect" else "disconnected"
        )
        connection.last_test_at = utcnow()
        db.session.commit()

        if device_status == "connect":
            flash("Token valid dan perangkat Fonnte terhubung.", "success")
        else:
            flash("Token valid, tetapi perangkat WhatsApp belum terhubung.", "warning")

    except requests.RequestException:
        db.session.rollback()
        flash("Tidak dapat menghubungi Fonnte API. Periksa koneksi server.", "danger")
    except Exception:
        db.session.rollback()
        flash("Pengujian Fonnte gagal karena kesalahan aplikasi.", "danger")

    return redirect(url_for("fonnte.settings"))
