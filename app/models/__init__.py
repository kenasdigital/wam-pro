
from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db


def utcnow():
    return datetime.now(timezone.utc)


class Tenant(db.Model):
    __tablename__ = "tenants"

    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(150), nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(150), nullable=False)
    plan = db.Column(db.String(30), default="starter")
    status = db.Column(db.String(20), default="active")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

    users = db.relationship("User", backref="tenant", lazy=True)
    customers = db.relationship("Customer", backref="tenant", lazy=True)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id"),
        nullable=True,
        index=True
    )
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), default="sales")
    status = db.Column(db.String(20), default="active")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Customer(db.Model):
    __tablename__ = "customers"

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id"),
        nullable=False,
        index=True
    )
    name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(25), nullable=False)
    source = db.Column(db.String(80))
    status = db.Column(db.String(30), default="new")
    consent_status = db.Column(db.String(20), default="unknown")
    opted_out = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


class Campaign(db.Model):
    __tablename__ = "campaigns"

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id"),
        nullable=False,
        index=True
    )
    name = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), default="draft")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)



class WhatsAppConnection(db.Model):
    __tablename__ = "whatsapp_connections"

    id = db.Column(db.Integer, primary_key=True)

    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id"),
        nullable=False,
        unique=True,
        index=True
    )

    phone_number_id = db.Column(db.String(100), nullable=False)
    waba_id = db.Column(db.String(100), nullable=False)

    encrypted_access_token = db.Column(db.Text, nullable=False)

    graph_version = db.Column(db.String(20), default="v27.0")

    connection_status = db.Column(
        db.String(30),
        default="not_tested"
    )

    verified_name = db.Column(db.String(150))
    display_phone_number = db.Column(db.String(50))

    last_test_at = db.Column(db.DateTime(timezone=True))

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=utcnow
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow
    )


class FonnteConnection(db.Model):
    __tablename__ = "fonnte_connections"

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id"),
        nullable=False,
        unique=True,
        index=True
    )
    encrypted_token = db.Column(db.Text, nullable=False)
    connection_status = db.Column(
        db.String(30),
        default="not_tested"
    )
    device = db.Column(db.String(100))
    device_status = db.Column(db.String(30))
    device_name = db.Column(db.String(150))
    quota = db.Column(db.String(50))
    last_test_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=utcnow
    )
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow
    )


class CampaignRecipient(db.Model):
    __tablename__ = "campaign_recipients"

    __table_args__ = (
        db.UniqueConstraint(
            "campaign_id",
            "customer_id",
            name="uq_campaign_customer"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id"),
        nullable=False,
        index=True
    )

    campaign_id = db.Column(
        db.Integer,
        db.ForeignKey("campaigns.id"),
        nullable=False,
        index=True
    )

    customer_id = db.Column(
        db.Integer,
        db.ForeignKey("customers.id"),
        nullable=False,
        index=True
    )

    status = db.Column(
        db.String(30),
        nullable=False,
        default="pending"
    )

    opened_at = db.Column(db.DateTime(timezone=True))
    sent_at = db.Column(db.DateTime(timezone=True))

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=utcnow
    )


class Subscription(db.Model):
    __tablename__ = "subscriptions"

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id"),
        nullable=False,
        unique=True,
        index=True
    )
    plan = db.Column(db.String(30), nullable=False, default="starter")
    status = db.Column(db.String(20), nullable=False, default="active")
    monthly_price = db.Column(db.Integer, nullable=False, default=0)
    starts_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    ends_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow
    )


class BillingInvoice(db.Model):
    __tablename__ = "billing_invoices"

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id"),
        nullable=False,
        index=True
    )
    invoice_no = db.Column(db.String(50), unique=True, nullable=False)
    plan = db.Column(db.String(30), nullable=False)
    amount = db.Column(db.Integer, nullable=False, default=0)
    period_start = db.Column(db.DateTime(timezone=True))
    period_end = db.Column(db.DateTime(timezone=True))
    status = db.Column(db.String(20), nullable=False, default="pending")
    issued_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    paid_at = db.Column(db.DateTime(timezone=True))


class FollowUp(db.Model):
    __tablename__ = "follow_ups"

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(
        db.Integer, db.ForeignKey("tenants.id"),
        nullable=False, index=True
    )
    customer_id = db.Column(
        db.Integer, db.ForeignKey("customers.id"),
        nullable=False, index=True
    )
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"),
        nullable=False, index=True
    )
    title = db.Column(db.String(150), nullable=False)
    due_at = db.Column(db.DateTime, nullable=False, index=True)
    status = db.Column(db.String(20), default="pending", nullable=False)
    notes = db.Column(db.Text)
    result = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    customer = db.relationship("Customer")
    assigned_user = db.relationship("User")
