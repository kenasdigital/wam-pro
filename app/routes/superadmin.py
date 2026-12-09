from datetime import datetime, timezone, date, time
import secrets

from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, abort
)
from flask_login import login_required, current_user
from sqlalchemy import select

from app import db
from app.models import (
    Tenant, User, Customer, Campaign,
    Subscription, BillingInvoice
)

superadmin = Blueprint("superadmin", __name__, url_prefix="/superadmin")


@superadmin.before_request
@login_required
def protect_superadmin():
    if current_user.role != "super_admin" or current_user.tenant_id is not None:
        abort(403)


@superadmin.route("/")
def index():
    tenants = db.session.scalars(
        select(Tenant).order_by(Tenant.created_at.desc())
    ).all()

    rows = []

    for tenant in tenants:
        rows.append({
            "tenant": tenant,
            "users": User.query.filter_by(tenant_id=tenant.id).count(),
            "customers": Customer.query.filter_by(tenant_id=tenant.id).count(),
            "campaigns": Campaign.query.filter_by(tenant_id=tenant.id).count()
        })

    return render_template(
        "superadmin.html",
        rows=rows,
        total_tenants=len(tenants),
        total_users=User.query.filter(User.tenant_id.isnot(None)).count()
    )


@superadmin.route("/tenant/<int:tenant_id>/update", methods=["POST"])
def update_tenant(tenant_id):
    tenant = db.session.get(Tenant, tenant_id)

    if tenant is None:
        abort(404)

    plan = request.form.get("plan", "").strip().lower()
    status = request.form.get("status", "").strip().lower()

    if plan not in {"starter", "business", "enterprise"}:
        abort(400)

    if status not in {"active", "suspended"}:
        abort(400)

    tenant.plan = plan
    tenant.status = status
    db.session.commit()

    flash("Data perusahaan berhasil diperbarui.", "success")
    return redirect(url_for("superadmin.index"))


@superadmin.route("/billing")
def billing():
    tenants = db.session.scalars(
        select(Tenant).order_by(Tenant.company_name)
    ).all()

    subscriptions = db.session.scalars(
        select(Subscription).order_by(Subscription.created_at.desc())
    ).all()

    invoices = db.session.scalars(
        select(BillingInvoice).order_by(
            BillingInvoice.issued_at.desc()
        ).limit(100)
    ).all()

    return render_template(
        "billing.html",
        tenants=tenants,
        subscriptions=subscriptions,
        invoices=invoices
    )


@superadmin.route("/billing/subscription/<int:tenant_id>", methods=["POST"])
def save_subscription(tenant_id):
    tenant = db.session.get(Tenant, tenant_id)

    if tenant is None:
        abort(404)

    plan = request.form.get("plan", "").strip().lower()
    status = request.form.get("status", "").strip().lower()
    price_text = request.form.get("monthly_price", "").strip()
    end_text = request.form.get("ends_at", "").strip()

    if plan not in {"starter", "business", "enterprise"}:
        abort(400)

    if status not in {"active", "pending", "expired", "cancelled"}:
        abort(400)

    try:
        price = int(price_text)
        if price < 0:
            raise ValueError
    except ValueError:
        flash("Harga harus berupa angka nol atau lebih.", "danger")
        return redirect(url_for("superadmin.billing"))

    ends_at = None
    if end_text:
        try:
            ends_at = datetime.combine(
                date.fromisoformat(end_text),
                time.max,
                tzinfo=timezone.utc
            )
        except ValueError:
            flash("Format tanggal tidak valid.", "danger")
            return redirect(url_for("superadmin.billing"))

    subscription = Subscription.query.filter_by(
        tenant_id=tenant.id
    ).first()

    if subscription is None:
        subscription = Subscription(
            tenant_id=tenant.id,
            starts_at=datetime.now(timezone.utc)
        )
        db.session.add(subscription)

    subscription.plan = plan
    subscription.status = status
    subscription.monthly_price = price
    subscription.ends_at = ends_at

    tenant.plan = plan

    db.session.commit()

    flash("Langganan perusahaan berhasil disimpan.", "success")
    return redirect(url_for("superadmin.billing"))


@superadmin.route("/billing/invoice/create", methods=["POST"])
def create_invoice():
    tenant_id = request.form.get("tenant_id", type=int)
    plan = request.form.get("plan", "").strip().lower()
    amount_text = request.form.get("amount", "").strip()
    start_text = request.form.get("period_start", "").strip()
    end_text = request.form.get("period_end", "").strip()

    tenant = db.session.get(Tenant, tenant_id) if tenant_id else None

    if tenant is None:
        abort(404)

    if plan not in {"starter", "business", "enterprise"}:
        abort(400)

    try:
        amount = int(amount_text)
        if amount <= 0:
            raise ValueError

        period_start = date.fromisoformat(start_text)
        period_end = date.fromisoformat(end_text)

        if period_end < period_start:
            raise ValueError

    except (ValueError, TypeError):
        flash("Nominal atau periode invoice tidak valid.", "danger")
        return redirect(url_for("superadmin.billing"))

    now = datetime.now(timezone.utc)
    invoice_no = (
        f"INV-{tenant.id}-{now.strftime('%Y%m%d%H%M%S')}-"
        f"{secrets.token_hex(3).upper()}"
    )

    invoice = BillingInvoice(
        tenant_id=tenant.id,
        invoice_no=invoice_no,
        plan=plan,
        amount=amount,
        period_start=datetime.combine(
            period_start, time.min, tzinfo=timezone.utc
        ),
        period_end=datetime.combine(
            period_end, time.max, tzinfo=timezone.utc
        ),
        status="pending"
    )

    db.session.add(invoice)
    db.session.commit()

    flash(f"Invoice {invoice_no} berhasil dibuat.", "success")
    return redirect(url_for("superadmin.billing"))


@superadmin.route("/billing/invoice/<int:invoice_id>/paid", methods=["POST"])
def mark_invoice_paid(invoice_id):
    invoice = db.session.get(BillingInvoice, invoice_id)

    if invoice is None:
        abort(404)

    if invoice.status != "pending":
        flash("Hanya invoice pending yang dapat dikonfirmasi.", "warning")
        return redirect(url_for("superadmin.billing"))

    now = datetime.now(timezone.utc)

    invoice.status = "paid"
    invoice.paid_at = now

    subscription = Subscription.query.filter_by(
        tenant_id=invoice.tenant_id
    ).first()

    if subscription is None:
        subscription = Subscription(
            tenant_id=invoice.tenant_id,
            starts_at=invoice.period_start or now
        )
        db.session.add(subscription)

    subscription.plan = invoice.plan
    subscription.status = "active"
    subscription.monthly_price = invoice.amount
    subscription.starts_at = invoice.period_start or now
    subscription.ends_at = invoice.period_end

    tenant = db.session.get(Tenant, invoice.tenant_id)
    tenant.plan = invoice.plan

    db.session.commit()

    flash("Pembayaran berhasil dicatat secara manual.", "success")
    return redirect(url_for("superadmin.billing"))
