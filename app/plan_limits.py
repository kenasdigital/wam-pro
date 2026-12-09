from datetime import datetime, timezone

from app import db
from app.models import Tenant, Subscription, User, Customer, Campaign


PLAN_LIMITS = {
    "starter": {
        "users": 3,
        "customers": 500,
        "campaigns": 10
    },
    "business": {
        "users": 10,
        "customers": 5000,
        "campaigns": 100
    },
    "enterprise": {
        "users": 50,
        "customers": 50000,
        "campaigns": None
    }
}


def get_plan_info(tenant_id):
    tenant = db.session.get(Tenant, tenant_id)

    if tenant is None:
        return None, None, "Perusahaan tidak ditemukan."

    subscription = Subscription.query.filter_by(
        tenant_id=tenant_id
    ).first()

    if subscription:
        if subscription.status != "active":
            return None, subscription, "Langganan perusahaan tidak aktif."

        if subscription.ends_at:
            end_date = subscription.ends_at

            if end_date.tzinfo is None:
                end_date = end_date.replace(tzinfo=timezone.utc)

            if end_date < datetime.now(timezone.utc):
                return None, subscription, "Masa langganan perusahaan telah berakhir."

        plan = subscription.plan
    else:
        # Kompatibilitas perusahaan lama yang belum memiliki subscription.
        plan = tenant.plan or "starter"

    limits = PLAN_LIMITS.get(plan)

    if limits is None:
        return None, subscription, "Paket perusahaan tidak valid."

    return limits, subscription, None


def check_plan_limit(tenant_id, resource):
    limits, subscription, error = get_plan_info(tenant_id)

    if error:
        return False, error

    if resource not in limits:
        return False, "Jenis batas paket tidak dikenal."

    limit = limits[resource]

    if limit is None:
        return True, None

    if resource == "users":
        current_count = User.query.filter_by(
            tenant_id=tenant_id
        ).count()

    elif resource == "customers":
        current_count = Customer.query.filter_by(
            tenant_id=tenant_id
        ).count()

    elif resource == "campaigns":
        now = datetime.now(timezone.utc)
        month_start = now.replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )

        current_count = Campaign.query.filter(
            Campaign.tenant_id == tenant_id,
            Campaign.created_at >= month_start
        ).count()

    else:
        return False, "Jenis batas paket tidak dikenal."

    if current_count >= limit:
        labels = {
            "users": "pengguna",
            "customers": "customer",
            "campaigns": "campaign bulan ini"
        }

        return False, (
            f"Batas paket tercapai: {current_count}/{limit} "
            f"{labels[resource]}. Silakan upgrade paket."
        )

    return True, None
