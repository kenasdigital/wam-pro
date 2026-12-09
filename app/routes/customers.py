
import re

from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, abort
)
from flask_login import login_required, current_user

from app import db
from app.models import Customer
from app.plan_limits import check_plan_limit

customers = Blueprint("customers", __name__)

@customers.before_request
def enforce_customer_permissions():
    if not current_user.is_authenticated:
        return None

    role = current_user.role
    endpoint = request.endpoint

    allowed_roles = {
        "customers.index": {"owner", "admin", "sales", "viewer", "super_admin"},
        "customers.create": {"owner", "admin", "sales"},
        "customers.edit": {"owner", "admin", "sales"},
        "customers.delete": {"owner", "admin"},
    }

    allowed = allowed_roles.get(endpoint)

    if allowed is None or role not in allowed:
        abort(403)


STATUSES = ["new", "contacted", "follow_up", "converted", "lost"]
CONSENTS = ["unknown", "yes", "no"]


def get_customer(customer_id):
    if current_user.tenant_id is None:
        abort(403)

    customer = Customer.query.filter_by(
        id=customer_id,
        tenant_id=current_user.tenant_id
    ).first_or_404()

    return customer


def validate_customer(form):
    name = form.get("name", "").strip()
    phone = form.get("phone", "").strip()
    source = form.get("source", "").strip()
    status = form.get("status", "new")
    consent = form.get("consent_status", "unknown")

    if not name or len(name) > 150:
        return None, "Nama wajib diisi dan maksimal 150 karakter."

    if not re.fullmatch(r"[0-9+ -]{8,20}", phone):
        return None, "Nomor WhatsApp tidak valid."

    if status not in STATUSES:
        return None, "Status pelanggan tidak valid."

    if consent not in CONSENTS:
        return None, "Status persetujuan tidak valid."

    data = {
        "name": name,
        "phone": phone,
        "source": source or None,
        "status": status,
        "consent_status": consent,
        "opted_out": consent == "no"
    }

    return data, None


@customers.route("/customers")
@login_required
def index():
    search = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()

    if current_user.role == "super_admin":
        query = Customer.query
    else:
        if current_user.tenant_id is None:
            abort(403)
        query = Customer.query.filter_by(
            tenant_id=current_user.tenant_id
        )

    if search:
        query = query.filter(
            db.or_(
                Customer.name.ilike(f"%{search}%"),
                Customer.phone.ilike(f"%{search}%")
            )
        )

    if status in STATUSES:
        query = query.filter_by(status=status)

    customer_list = query.order_by(Customer.id.desc()).all()

    return render_template(
        "customers.html",
        customers=customer_list,
        search=search,
        selected_status=status
    )

@customers.route("/customers/new", methods=["GET", "POST"])
@login_required
def create():
    if current_user.tenant_id is None:
        abort(403)

    if request.method == "POST":
        allowed, message = check_plan_limit(
            current_user.tenant_id, "customers"
        )
        if not allowed:
            flash(message, "warning")
            return redirect(url_for("customers.index"))

        data, error = validate_customer(request.form)

        if error:
            flash(error, "danger")
        else:
            duplicate = Customer.query.filter_by(
                tenant_id=current_user.tenant_id,
                phone=data["phone"]
            ).first()

            if duplicate:
                flash("Nomor WhatsApp sudah terdaftar.", "warning")
            else:
                customer = Customer(
                    tenant_id=current_user.tenant_id,
                    **data
                )
                db.session.add(customer)
                db.session.commit()

                flash("Pelanggan berhasil ditambahkan.", "success")
                return redirect(url_for("customers.index"))

    return render_template(
        "customer_form.html",
        customer=None,
        page_title="Tambah Pelanggan"
    )


@customers.route(
    "/customers/<int:customer_id>/edit",
    methods=["GET", "POST"]
)
@login_required
def edit(customer_id):
    customer = get_customer(customer_id)

    if request.method == "POST":
        data, error = validate_customer(request.form)

        if error:
            flash(error, "danger")
        else:
            duplicate = Customer.query.filter(
                Customer.tenant_id == current_user.tenant_id,
                Customer.phone == data["phone"],
                Customer.id != customer.id
            ).first()

            if duplicate:
                flash("Nomor WhatsApp sudah digunakan.", "warning")
            else:
                for key, value in data.items():
                    setattr(customer, key, value)

                db.session.commit()
                flash("Data pelanggan berhasil diperbarui.", "success")
                return redirect(url_for("customers.index"))

    return render_template(
        "customer_form.html",
        customer=customer,
        page_title="Edit Pelanggan"
    )


@customers.route(
    "/customers/<int:customer_id>/delete",
    methods=["POST"]
)
@login_required
def delete(customer_id):
    customer = get_customer(customer_id)

    db.session.delete(customer)
    db.session.commit()

    flash("Pelanggan berhasil dihapus.", "success")
    return redirect(url_for("customers.index"))
