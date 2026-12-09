
import os
import re
import requests

from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, abort
)
from flask_login import login_required, current_user

from app import db, limiter
from app.models import WhatsAppConnection, utcnow
from app.security import encrypt_secret, decrypt_secret

whatsapp = Blueprint("whatsapp", __name__)

ALLOWED_ROLES = ("owner", "admin")
ID_PATTERN = re.compile(r"^[0-9]{5,30}$")
GRAPH_VERSION_PATTERN = re.compile(r"^v[0-9]{1,2}\.[0-9]{1,2}$")

def check_access():
    if current_user.tenant_id is None:
        abort(403)

    if current_user.role not in ALLOWED_ROLES:
        abort(403)


def get_connection():
    return WhatsAppConnection.query.filter_by(
        tenant_id=current_user.tenant_id
    ).first()


def validate_settings(phone_number_id, waba_id, access_token):
    if not ID_PATTERN.fullmatch(phone_number_id):
        return "Phone Number ID harus berupa angka 5–30 digit."

    if not ID_PATTERN.fullmatch(waba_id):
        return "WABA ID harus berupa angka 5–30 digit."

    if access_token and (
        len(access_token) < 20 or len(access_token) > 4096
    ):
        return "Panjang Access Token tidak valid."

    return None


@whatsapp.route("/whatsapp/settings", methods=["GET", "POST"])
@login_required
def settings():
    check_access()
    connection = get_connection()

    if request.method == "POST":
        phone_number_id = request.form.get(
            "phone_number_id", ""
        ).strip()

        waba_id = request.form.get("waba_id", "").strip()
        access_token = request.form.get("access_token", "").strip()

        error = validate_settings(
            phone_number_id, waba_id, access_token
        )

        if error:
            flash(error, "danger")
            return redirect(url_for("whatsapp.settings"))

        if connection is None and not access_token:
            flash(
                "Access Token wajib diisi untuk koneksi pertama.",
                "danger"
            )
            return redirect(url_for("whatsapp.settings"))

        if connection is None:
            connection = WhatsAppConnection(
                tenant_id=current_user.tenant_id,
                phone_number_id=phone_number_id,
                waba_id=waba_id,
                encrypted_access_token=encrypt_secret(access_token),
                graph_version=os.getenv(
                    "META_GRAPH_VERSION", "v27.0"
                ),
                connection_status="not_tested"
            )
            db.session.add(connection)
        else:
            connection.phone_number_id = phone_number_id
            connection.waba_id = waba_id

            if access_token:
                connection.encrypted_access_token = encrypt_secret(
                    access_token
                )

            connection.connection_status = "not_tested"

        db.session.commit()

        flash(
            "Pengaturan WhatsApp berhasil disimpan.",
            "success"
        )
        return redirect(url_for("whatsapp.settings"))

    return render_template(
        "whatsapp_settings.html",
        connection=connection
    )


@whatsapp.route("/whatsapp/test", methods=["POST"])
@login_required
@limiter.limit("3 per 15 minutes")
def test_connection():
    check_access()
    connection = get_connection()

    if connection is None:
        flash(
            "Simpan pengaturan WhatsApp terlebih dahulu.",
            "warning"
        )
        return redirect(url_for("whatsapp.settings"))

    try:
        version = connection.graph_version or os.getenv(
            "META_GRAPH_VERSION", "v27.0"
        )

        if not GRAPH_VERSION_PATTERN.fullmatch(version):
            raise ValueError("Graph API version tidak valid.")

        token = decrypt_secret(
            connection.encrypted_access_token
        )

        base_url = f"https://graph.facebook.com/{version}"
        headers = {"Authorization": f"Bearer {token}"}

        waba_response = requests.get(
            f"{base_url}/{connection.waba_id}",
            headers=headers,
            timeout=20
        )

        waba_data = waba_response.json()

        if not waba_response.ok:
            error = waba_data.get("error", {}).get(
                "message", "WABA tidak dapat diakses."
            )
            raise ValueError(
                "Pemeriksaan WABA gagal: " + error[:200]
            )

        phone_response = requests.get(
            f"{base_url}/{connection.phone_number_id}",
            params={
                "fields": "id,display_phone_number,verified_name"
            },
            headers=headers,
            timeout=20
        )

        phone_data = phone_response.json()

        if not phone_response.ok:
            error = phone_data.get("error", {}).get(
                "message", "Nomor WhatsApp tidak dapat diakses."
            )
            raise ValueError(
                "Pemeriksaan nomor gagal: " + error[:200]
            )

        if str(phone_data.get("id")) != str(
            connection.phone_number_id
        ):
            raise ValueError("Phone Number ID tidak cocok.")

        connection.connection_status = "connected"
        connection.verified_name = phone_data.get("verified_name")
        connection.display_phone_number = phone_data.get(
            "display_phone_number"
        )
        connection.last_test_at = utcnow()

        db.session.commit()

        flash(
            "Koneksi Meta berhasil diuji.",
            "success"
        )

    except requests.RequestException:
        db.session.rollback()
        flash(
            "Tidak dapat menghubungi Meta API.",
            "danger"
        )

    except ValueError as error:
        connection.connection_status = "failed"
        db.session.commit()

        flash(
            "Tes koneksi gagal: " + str(error),
            "danger"
        )

    except Exception:
        db.session.rollback()
        flash(
            "Tes koneksi gagal karena kesalahan aplikasi.",
            "danger"
        )

    return redirect(url_for("whatsapp.settings"))
