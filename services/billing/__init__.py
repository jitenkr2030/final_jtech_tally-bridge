"""
JTech Tally Bridge - Self-service billing + license delivery.

Public modules:
- razorpay_subscriptions: Razorpay Subscription API client
- auto_license:           Generate + deliver licenses on payment
"""

from services.billing.razorpay_subscriptions import RazorpayBilling, PLANS
from services.billing.auto_license import (
    generate_customer_license,
    save_license_record,
    email_license_to_customer,
    get_customer_license,
    list_customer_licenses,
)

__all__ = [
    "RazorpayBilling",
    "PLANS",
    "generate_customer_license",
    "save_license_record",
    "email_license_to_customer",
    "get_customer_license",
    "list_customer_licenses",
]
