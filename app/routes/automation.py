from datetime import datetime, timedelta
from urllib.parse import quote
from flask import (
    Blueprint, render_template, request, redirect,
    url_for, flash, abort, jsonify
)
from flask_login import login_required, current_user
from app import db
from app.models import FollowUp, Customer
from app.plan_limits import check_plan_limit

automation = Blueprint("automation", __name__)

EDIT_ROLES = {"owner", "admin", "sales"}
STATUSES = ["pending", "in_progress", "completed", "cancelled"]


def tenant_check():
    if current_user.tenant_id is None:
        abort(403)


def get_followup(followup_id):
    tenant_check()
    return FollowUp.query.filter_by(
        id=followup_id,
        tenant_id=current_user.tenant_id
    ).first_or_404()


def normalize_phone(value):
    phone = "".join(ch for ch in str(value) if ch.isdigit())
    if phone.startswith("0"):
        phone = "62" + phone[1:]
    elif phone.startswith("8"):
        phone = "62" + phone
    if not 8 <= len(phone) <= 15:
        return None
    return phone


@automation.route("/automation")
@login_required
def index():
    tenant_check()
    selected = request.args.get("status", "all")
    query = FollowUp.query.filter_by(
        tenant_id=current_user.tenant_id
    )

    if selected in STATUSES:
        query = query.filter_by(status=selected)

    now = datetime.now()
    start_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = start_today + timedelta(days=1)

    if selected == "today":
        query = query.filter(
            FollowUp.due_at >= start_today,
            FollowUp.due_at < tomorrow
        )
    elif selected == "overdue":
        query = query.filter(
            FollowUp.due_at < now,
            FollowUp.status.in_(["pending", "in_progress"])
        )

    items = query.order_by(FollowUp.due_at.asc()).all()
    base = FollowUp.query.filter_by(tenant_id=current_user.tenant_id)

    counts = {
        "all": base.count(),
        "today": base.filter(
            FollowUp.due_at >= start_today,
            FollowUp.due_at < tomorrow
        ).count(),
        "overdue": base.filter(
            FollowUp.due_at < now,
            FollowUp.status.in_(["pending", "in_progress"])
        ).count(),
        "completed": base.filter_by(status="completed").count()
    }

    return render_template(
        "automation.html",
        items=items,
        selected=selected,
        counts=counts,
        now=now
    )


@automation.route("/automation/new", methods=["GET", "POST"])
@login_required
def create():
    tenant_check()
    if current_user.role not in EDIT_ROLES:
        abort(403)

    customers = Customer.query.filter_by(
        tenant_id=current_user.tenant_id
    ).order_by(Customer.name.asc()).all()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        customer_ids = request.form.getlist("customer_ids", type=int)
        due_text = request.form.get("due_at", "")
        notes = request.form.get("notes", "").strip()

        try:
            due_at = datetime.strptime(due_text, "%Y-%m-%dT%H:%M")
        except (ValueError, TypeError):
            due_at = None

        customer_ids = list(dict.fromkeys(customer_ids))
        selected_customers = Customer.query.filter(
            Customer.tenant_id == current_user.tenant_id,
            Customer.id.in_(customer_ids)
        ).all() if customer_ids else []

        if not title or len(title) > 150:
            flash("Judul wajib diisi (maksimal 150 karakter).", "danger")
        elif not due_at:
            flash("Tanggal dan jam follow-up tidak valid.", "danger")
        elif not customer_ids:
            flash("Pilih minimal satu pelanggan.", "warning")
        elif len(selected_customers) != len(customer_ids):
            flash("Ada pelanggan yang tidak valid.", "danger")
        else:
            for customer in selected_customers:
                item = FollowUp(
                    tenant_id=current_user.tenant_id,
                    customer_id=customer.id,
                    user_id=current_user.id,
                    title=title,
                    due_at=due_at,
                    notes=notes,
                    status="pending"
                )
                db.session.add(item)

            db.session.commit()
            flash(
                f"{len(selected_customers)} jadwal follow-up berhasil dibuat.",
                "success"
            )
            return redirect(url_for("automation.index"))

    return render_template(
        "automation_form.html",
        item=None,
        customers=customers
    )


@automation.route("/automation/import-contacts", methods=["POST"])
@login_required
def import_contacts():
    tenant_check()
    if current_user.role not in EDIT_ROLES:
        abort(403)

    data = request.get_json(silent=True) or {}
    contacts = data.get("contacts", [])

    if not isinstance(contacts, list) or not contacts:
        return jsonify(ok=False, message="Tidak ada kontak yang dipilih."), 400

    existing = Customer.query.filter_by(
        tenant_id=current_user.tenant_id
    ).all()

    existing_phones = {
        normalize_phone(customer.phone)
        for customer in existing
    }

    imported = 0
    skipped = 0

    for contact in contacts:
        if not isinstance(contact, dict):
            skipped += 1
            continue

        name = str(contact.get("name") or "").strip()[:150]
        raw_phone = contact.get("phone") or ""
        phone = normalize_phone(raw_phone)

        if not name or not phone or phone in existing_phones:
            skipped += 1
            continue

        allowed, message = check_plan_limit(
            current_user.tenant_id, "customers"
        )
        if not allowed:
            db.session.commit()
            return jsonify(
                ok=True,
                imported=imported,
                skipped=skipped,
                message=message
            )

        customer = Customer(
            tenant_id=current_user.tenant_id,
            name=name,
            phone=phone,
            source="Kontak HP",
            status="new",
            consent_status="unknown",
            opted_out=False
        )
        db.session.add(customer)
        db.session.flush()
        existing_phones.add(phone)
        imported += 1

    db.session.commit()

    return jsonify(
        ok=True,
        imported=imported,
        skipped=skipped,
        message="Kontak selesai diproses."
    )


@automation.route(
    "/automation/<int:followup_id>/edit",
    methods=["GET", "POST"]
)
@login_required
def edit(followup_id):
    tenant_check()
    if current_user.role not in EDIT_ROLES:
        abort(403)

    item = get_followup(followup_id)
    customers = Customer.query.filter_by(
        tenant_id=current_user.tenant_id
    ).order_by(Customer.name.asc()).all()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        customer_id = request.form.get("customer_id", type=int)
        due_text = request.form.get("due_at", "")
        status = request.form.get("status", "")
        notes = request.form.get("notes", "").strip()
        result = request.form.get("result", "").strip()

        customer = Customer.query.filter_by(
            id=customer_id,
            tenant_id=current_user.tenant_id
        ).first()

        try:
            due_at = datetime.strptime(due_text, "%Y-%m-%dT%H:%M")
        except (ValueError, TypeError):
            due_at = None

        if not title or len(title) > 150:
            flash("Judul wajib diisi (maksimal 150 karakter).", "danger")
        elif not customer:
            flash("Pelanggan tidak valid.", "danger")
        elif not due_at or status not in STATUSES:
            flash("Tanggal, jam, atau status tidak valid.", "danger")
        else:
            item.title = title
            item.customer_id = customer.id
            item.due_at = due_at
            item.status = status
            item.notes = notes
            item.result = result
            db.session.commit()
            flash("Follow-up berhasil diperbarui.", "success")
            return redirect(url_for("automation.index"))

    return render_template(
        "automation_form.html",
        item=item,
        customers=customers
    )


@automation.route(
    "/automation/<int:followup_id>/complete",
    methods=["POST"]
)
@login_required
def complete(followup_id):
    tenant_check()
    if current_user.role not in EDIT_ROLES:
        abort(403)

    item = get_followup(followup_id)
    item.status = "completed"
    db.session.commit()
    flash("Follow-up ditandai selesai.", "success")
    return redirect(url_for("automation.index"))


@automation.route(
    "/automation/<int:followup_id>/delete",
    methods=["POST"]
)
@login_required
def delete(followup_id):
    tenant_check()
    if current_user.role not in {"owner", "admin"}:
        abort(403)

    item = get_followup(followup_id)
    db.session.delete(item)
    db.session.commit()
    flash("Jadwal follow-up dihapus.", "success")
    return redirect(url_for("automation.index"))


@automation.route("/automation/<int:followup_id>/whatsapp")
@login_required
def open_whatsapp(followup_id):
    tenant_check()
    item = get_followup(followup_id)
    customer = item.customer

    if customer.tenant_id != current_user.tenant_id:
        abort(403)

    if customer.opted_out or customer.consent_status != "yes":
        flash(
            "WhatsApp tidak dapat dibuka: pelanggan belum memberikan "
            "persetujuan atau sudah memilih berhenti.",
            "warning"
        )
        return redirect(url_for("automation.index"))

    phone = normalize_phone(customer.phone)
    if not phone:
        flash("Nomor WhatsApp pelanggan tidak valid.", "danger")
        return redirect(url_for("automation.index"))

    message = (
        f"Halo {customer.name}, kami ingin menindaklanjuti "
        f"komunikasi terkait {item.title}. Apakah ada waktu "
        f"untuk berdiskusi?"
    )

    return redirect(
        "https://wa.me/" + phone + "?text=" + quote(message)
    )
