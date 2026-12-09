from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, abort
)
from flask_login import login_required, current_user
from urllib.parse import quote_plus
import re

from app import db
from sqlalchemy.exc import IntegrityError
from app.models import (
    Campaign, Customer, CampaignRecipient, Tenant, utcnow
)
from app.plan_limits import check_plan_limit

campaigns = Blueprint("campaigns", __name__)

@campaigns.before_request
def enforce_campaign_permissions():
    if not current_user.is_authenticated:
        return None

    role = current_user.role
    endpoint = request.endpoint

    allowed_roles = {
        "campaigns.index": {"owner", "admin", "sales", "viewer", "super_admin"},
        "campaigns.create": {"owner", "admin", "sales"},
        "campaigns.edit": {"owner", "admin", "sales"},
        "campaigns.queue": {"owner", "admin", "sales", "viewer"},
        "campaigns.open_whatsapp": {"owner", "admin", "sales"},
        "campaigns.update_recipient_status": {"owner", "admin", "sales"},
        "campaigns.delete": {"owner", "admin"},
    }

    allowed = allowed_roles.get(endpoint)

    if allowed is None or role not in allowed:
        abort(403)

    if endpoint == "campaigns.queue" and request.method == "POST":
        if role not in {"owner", "admin", "sales"}:
            abort(403)



def get_campaign(campaign_id):
    if current_user.tenant_id is None:
        abort(403)

    return Campaign.query.filter_by(
        id=campaign_id,
        tenant_id=current_user.tenant_id
    ).first_or_404()


def get_recipient(recipient_id):
    if current_user.tenant_id is None:
        abort(403)

    return CampaignRecipient.query.filter_by(
        id=recipient_id,
        tenant_id=current_user.tenant_id
    ).first_or_404()


def normalize_phone(phone):
    digits = re.sub(r"\D", "", phone or "")

    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits

    if len(digits) < 10 or len(digits) > 15:
        return None

    return digits


def personalized_message(message, customer):
    return (
        message
        .replace("{{nama}}", customer.name)
        .replace("{nama}", customer.name)
    )


@campaigns.route("/campaigns")
@login_required
def index():
    if current_user.role == "super_admin":
        campaign_rows = (
            db.session.query(Campaign, Tenant.company_name)
            .join(Tenant, Campaign.tenant_id == Tenant.id)
            .order_by(Campaign.id.desc())
            .all()
        )

        campaign_list = []
        for campaign, company_name in campaign_rows:
            campaign.company_name = company_name
            campaign_list.append(campaign)

        eligible_count = Customer.query.filter_by(
            consent_status="yes",
            opted_out=False
        ).count()
    else:
        if current_user.tenant_id is None:
            abort(403)

        campaign_list = Campaign.query.filter_by(
            tenant_id=current_user.tenant_id
        ).order_by(Campaign.id.desc()).all()

        eligible_count = Customer.query.filter_by(
            tenant_id=current_user.tenant_id,
            consent_status="yes",
            opted_out=False
        ).count()

    return render_template(
        "campaigns.html",
        campaigns=campaign_list,
        eligible_count=eligible_count
    )

@campaigns.route("/campaigns/new", methods=["GET", "POST"])
@login_required
def create():
    if current_user.tenant_id is None:
        abort(403)

    if request.method == "POST":
        allowed, message = check_plan_limit(
            current_user.tenant_id, "campaigns"
        )
        if not allowed:
            flash(message, "warning")
            return redirect(url_for("campaigns.index"))

        name = request.form.get("name", "").strip()
        message = request.form.get("message", "").strip()

        if not name or len(name) > 150:
            flash("Nama campaign wajib diisi (maksimal 150 karakter).", "danger")
        elif not message:
            flash("Isi pesan campaign wajib diisi.", "danger")
        elif len(message) > 4000:
            flash("Pesan campaign maksimal 4.000 karakter.", "danger")

        else:
            campaign = Campaign(
                tenant_id=current_user.tenant_id,
                name=name,
                message=message,
                status="draft"
            )

            db.session.add(campaign)
            db.session.commit()

            flash("Campaign berhasil disimpan sebagai draft.", "success")
            return redirect(url_for("campaigns.index"))

    return render_template(
        "campaign_form.html",
        campaign=None,
        page_title="Buat Campaign"
    )


@campaigns.route(
    "/campaigns/<int:campaign_id>/edit",
    methods=["GET", "POST"]
)
@login_required
def edit(campaign_id):
    campaign = get_campaign(campaign_id)

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        message = request.form.get("message", "").strip()

        if not name or len(name) > 150:
            flash("Nama campaign wajib diisi (maksimal 150 karakter).", "danger")
        elif not message:
            flash("Isi pesan campaign wajib diisi.", "danger")
        elif len(message) > 4000:
            flash("Pesan campaign maksimal 4.000 karakter.", "danger")
        else:
            campaign.name = name
            campaign.message = message
            db.session.commit()

            flash("Campaign berhasil diperbarui.", "success")
            return redirect(url_for("campaigns.index"))

    return render_template(
        "campaign_form.html",
        campaign=campaign,
        page_title="Edit Campaign"
    )


@campaigns.route(
    "/campaigns/<int:campaign_id>/queue",
    methods=["GET", "POST"]
)
@login_required
def queue(campaign_id):
    campaign = get_campaign(campaign_id)

    if request.method == "POST":
        batch_size = 500
        last_id = 0
        added = 0
        failed = False

        while True:
            eligible_customers = Customer.query.filter(
                Customer.tenant_id == current_user.tenant_id,
                Customer.consent_status == "yes",
                Customer.opted_out.is_(False),
                Customer.id > last_id
            ).order_by(Customer.id.asc()).limit(batch_size).all()

            if not eligible_customers:
                break

            last_id = eligible_customers[-1].id
            customer_ids = [c.id for c in eligible_customers]

            existing_ids = {
                row[0]
                for row in CampaignRecipient.query.with_entities(
                    CampaignRecipient.customer_id
                ).filter(
                    CampaignRecipient.tenant_id == current_user.tenant_id,
                    CampaignRecipient.campaign_id == campaign.id,
                    CampaignRecipient.customer_id.in_(customer_ids)
                ).all()
            }

            new_recipients = [
                CampaignRecipient(
                    tenant_id=current_user.tenant_id,
                    campaign_id=campaign.id,
                    customer_id=customer.id,
                    status="pending"
                )
                for customer in eligible_customers
                if customer.id not in existing_ids
            ]

            if new_recipients:
                try:
                    db.session.add_all(new_recipients)
                    db.session.commit()
                    added += len(new_recipients)
                except IntegrityError:
                    db.session.rollback()
                    failed = True
                    break

        if failed:
            flash(
                f"Antrean terhenti karena konflik data. "
                f"{added} penerima sebelumnya berhasil ditambahkan. "
                "Silakan periksa antrean sebelum mencoba kembali.",
                "warning"
            )
        else:
            flash(
                f"{added} penerima baru ditambahkan ke antrean.",
                "success"
            )

        return redirect(
            url_for("campaigns.queue", campaign_id=campaign.id)
        )

    recipients = CampaignRecipient.query.filter_by(
        tenant_id=current_user.tenant_id,
        campaign_id=campaign.id
    ).order_by(CampaignRecipient.id.asc()).all()

    rows = []
    for recipient in recipients:
        customer = Customer.query.filter_by(
            id=recipient.customer_id,
            tenant_id=current_user.tenant_id
        ).first()

        if customer is not None:
            rows.append((recipient, customer))

    counts = {
        "pending": sum(1 for r, c in rows if r.status == "pending"),
        "opened": sum(1 for r, c in rows if r.status == "opened"),
        "sent": sum(1 for r, c in rows if r.status == "sent"),
        "skipped": sum(1 for r, c in rows if r.status == "skipped")
    }

    return render_template(
        "campaign_queue.html",
        campaign=campaign,
        rows=rows,
        counts=counts
    )


@campaigns.route(
    "/campaigns/recipient/<int:recipient_id>/open",
    methods=["POST"]
)
@login_required
def open_whatsapp(recipient_id):
    recipient = get_recipient(recipient_id)

    campaign = Campaign.query.filter_by(
        id=recipient.campaign_id,
        tenant_id=current_user.tenant_id
    ).first_or_404()

    customer = Customer.query.filter_by(
        id=recipient.customer_id,
        tenant_id=current_user.tenant_id,
        consent_status="yes",
        opted_out=False
    ).first_or_404()

    phone = normalize_phone(customer.phone)

    if not phone:
        flash("Nomor pelanggan tidak valid.", "danger")
        return redirect(url_for(
            "campaigns.queue",
            campaign_id=campaign.id
        ))

    message = personalized_message(campaign.message, customer)

    recipient.status = "opened"
    recipient.opened_at = utcnow()
    db.session.commit()

    whatsapp_url = (
        f"https://wa.me/{phone}?text={quote_plus(message)}"
    )

    return redirect(whatsapp_url)


@campaigns.route(
    "/campaigns/recipient/<int:recipient_id>/status",
    methods=["POST"]
)
@login_required
def update_recipient_status(recipient_id):
    recipient = get_recipient(recipient_id)

    campaign = Campaign.query.filter_by(
        id=recipient.campaign_id,
        tenant_id=current_user.tenant_id
    ).first_or_404()

    action = request.form.get("action", "")

    if action == "sent":
        customer = Customer.query.filter_by(
            id=recipient.customer_id,
            tenant_id=current_user.tenant_id,
            consent_status="yes",
            opted_out=False
        ).first()

        if customer is None:
            abort(403)

        recipient.status = "sent"
        recipient.sent_at = utcnow()
        flash(
            "Status dicatat sebagai sudah dikirim manual.",
            "success"
        )

    elif action == "skipped":
        recipient.status = "skipped"
        flash("Penerima ditandai dilewati.", "info")

    elif action == "pending":
        recipient.status = "pending"
        recipient.sent_at = None
        flash("Penerima dikembalikan ke antrean.", "info")

    else:
        abort(400)

    db.session.commit()

    return redirect(url_for(
        "campaigns.queue",
        campaign_id=campaign.id
    ))


@campaigns.route(
    "/campaigns/<int:campaign_id>/delete",
    methods=["POST"]
)
@login_required
def delete(campaign_id):
    campaign = get_campaign(campaign_id)

    CampaignRecipient.query.filter_by(
        tenant_id=current_user.tenant_id,
        campaign_id=campaign.id
    ).delete(synchronize_session=False)

    db.session.delete(campaign)
    db.session.commit()

    flash("Campaign dan antrean penerimanya berhasil dihapus.", "success")
    return redirect(url_for("campaigns.index"))
