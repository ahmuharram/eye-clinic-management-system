"""
Contracts, contract prices and claims.

A contract invoice is not paid at the reception: the insurer or company
pays later. Unpaid invoices of one contract are collected into a CLAIM;
when the money arrives it is entered once on the claim and shared out over
the invoices, oldest first. Claim money is never cash, so it does not go
through the reception drawer.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import func

from backend.database.concurrency import lock
from backend.database.transaction import db_write
from backend.models.billing import Billing
from backend.models.contracts import (
    Claim,
    ClaimPayment,
    Contract,
    ContractPrice,
    InvoiceContract,
)
from backend.models.patient import Patient
from backend.models.payment import Payment
from backend.models.service_price import ServicePrice
from backend.security.authorization import require_permission, requires
from backend.security.session import get_current_user
from backend.services.audit_service import log_action
from backend.services.payment_service import (
    METHODS,
    _lock_invoice,
    _money,
    _parse_amount,
    _paid_sum,
    generate_receipt_number,
    recalculate_invoice,
)

ZERO = Decimal("0.00")

CLAIM_METHODS = tuple(m for m in METHODS if m != "Cash")

PRIVATE = "Private (no contract)"


def _who():

    return getattr(get_current_user(), "username", None)


def _patient_name(patient):

    return (
        f"{patient.first_name} {patient.last_name or ''}".strip()
        if patient else ""
    )


# ----------------------------------------------------------
# Contract types and prices
# ----------------------------------------------------------

def list_contracts(db, include_inactive=True):

    query = db.query(Contract)

    if not include_inactive:
        query = query.filter(Contract.active.is_(True))

    return query.order_by(Contract.name).all()


@requires("contracts.manage")
@db_write
def add_contract(db, name):

    name = (name or "").strip()

    if not name:
        raise Exception("Enter the contract name.")

    if (
        db.query(Contract)
        .filter(func.lower(Contract.name) == name.lower()).first()
    ):
        raise Exception("A contract with this name already exists.")

    contract = Contract(name=name[:100], active=True)
    db.add(contract)
    db.flush()

    log_action(db, "CONTRACT_SAVED", "contract", contract.id, name)

    db.commit()
    db.refresh(contract)

    return contract


@requires("contracts.manage")
@db_write
def update_contract(db, contract_id, name, active):

    contract = db.get(Contract, contract_id)

    if not contract:
        raise Exception("Contract not found.")

    name = (name or "").strip()

    if not name:
        raise Exception("Enter the contract name.")

    clash = (
        db.query(Contract)
        .filter(func.lower(Contract.name) == name.lower(),
                Contract.id != contract_id).first()
    )

    if clash:
        raise Exception("A contract with this name already exists.")

    contract.name = name[:100]
    contract.active = bool(active)

    log_action(
        db, "CONTRACT_SAVED", "contract", contract_id,
        f"{name} ({'active' if active else 'inactive'})"
    )

    db.commit()


@requires("contracts.manage")
@db_write
def set_contract_price(db, contract_id, service_price_id, price):

    """price None or empty removes the special price."""

    if not db.get(Contract, contract_id):
        raise Exception("Contract not found.")

    service = db.get(ServicePrice, service_price_id)

    if not service:
        raise Exception("Choose a service from the price list.")

    row = db.get(ContractPrice, (contract_id, service_price_id))

    if price is None or str(price).strip() == "":

        if row:
            db.delete(row)

    else:

        try:
            amount = _money(Decimal(str(price).strip().replace(",", ".")))
        except (InvalidOperation, ValueError):
            raise Exception("The price must be a number.")

        if amount < 0:
            raise Exception("The price cannot be negative.")

        if not row:
            row = ContractPrice(
                contract_id=contract_id, service_price_id=service_price_id)
            db.add(row)

        row.price = amount

    log_action(
        db, "CONTRACT_PRICE_SET", "contract", contract_id,
        f"{service.name}: {price}"
    )

    db.commit()


def list_contract_prices(db, contract_id):

    require_permission("contracts.manage")

    rows = (
        db.query(ContractPrice, ServicePrice)
        .join(ServicePrice, ServicePrice.id == ContractPrice.service_price_id)
        .filter(ContractPrice.contract_id == contract_id)
        .order_by(ServicePrice.category, ServicePrice.name).all()
    )

    return [
        {"service_id": s.id, "service": s.name, "category": s.category,
         "list_price": _money(s.price), "price": _money(c.price)}
        for c, s in rows
    ]


def get_contract_price(db, billing_id, service_price_id):

    """The contract price for a service on an invoice, or None."""

    link = db.get(InvoiceContract, billing_id)

    if not link:
        return None

    row = db.get(ContractPrice, (link.contract_id, service_price_id))

    return _money(row.price) if row else None


# ----------------------------------------------------------
# An invoice's contract
# ----------------------------------------------------------

def get_invoice_contract(db, billing_id):

    """(contract id, name, claim id) or (None, '', None)."""

    link = db.get(InvoiceContract, billing_id)

    if not link:
        return None, "", None

    contract = db.get(Contract, link.contract_id)

    return link.contract_id, contract.name if contract else "", link.claim_id


@requires("billing.edit")
@db_write
def set_invoice_contract(db, billing_id, contract_id):

    """contract_id None = private patient. Prices of lines already on the
    invoice are not changed."""

    invoice = _lock_invoice(db, billing_id)

    link = db.get(InvoiceContract, billing_id)

    if link and link.claim_id:
        raise Exception(
            "This invoice is in a claim. Take it out of the claim first."
        )

    if contract_id is None:

        if link:
            db.delete(link)

        detail = "private"

    else:

        contract = db.get(Contract, contract_id)

        if not contract or not contract.active:
            raise Exception("Choose an active contract.")

        if link:
            link.contract_id = contract_id
        else:
            db.add(InvoiceContract(
                billing_id=billing_id, contract_id=contract_id))

        detail = contract.name

    log_action(
        db, "INVOICE_CONTRACT_SET", "invoice", invoice.id,
        f"{invoice.invoice_number}: {detail}"
    )

    db.commit()


# ----------------------------------------------------------
# Claims
# ----------------------------------------------------------

def _invoice_row(invoice, patient):

    total = _money(invoice.total_amount)
    paid = _money(invoice.paid_amount)

    return {
        "id": invoice.id,
        "number": invoice.invoice_number,
        "patient": _patient_name(patient),
        "date": invoice.created_at.astimezone().date()
        if invoice.created_at else None,
        "total": total,
        "paid": paid,
        "balance": total - paid,
        "status": invoice.payment_status,
    }


def claim_candidates(db, contract_id):

    """Invoices of a contract that are unpaid and not in a claim yet."""

    require_permission("claims.manage")

    rows = (
        db.query(Billing, Patient)
        .join(InvoiceContract, InvoiceContract.billing_id == Billing.id)
        .outerjoin(Patient, Patient.id == Billing.patient_id)
        .filter(InvoiceContract.contract_id == contract_id,
                InvoiceContract.claim_id.is_(None),
                Billing.total_amount > Billing.paid_amount)
        .order_by(Billing.id).all()
    )

    return [_invoice_row(b, p) for b, p in rows]


def _next_claim_number(db):

    year = date.today().strftime("%y")

    last = (
        db.query(func.count(Claim.id))
        .filter(Claim.claim_no.like(f"{year}-%")).scalar()
    ) or 0

    number = last + 1

    while db.query(Claim).filter(
        Claim.claim_no == f"{year}-{number:04d}"
    ).first():
        number += 1

    return f"{year}-{number:04d}"


@requires("claims.manage")
@db_write
def create_claim(db, contract_id, billing_ids, notes=""):

    contract = db.get(Contract, contract_id)

    if not contract:
        raise Exception("Choose a contract.")

    billing_ids = list(dict.fromkeys(billing_ids or []))

    if not billing_ids:
        raise Exception("Choose at least one invoice.")

    lock(db, "claim-number")

    invoices = []

    for billing_id in billing_ids:

        invoice = _lock_invoice(db, billing_id)
        link = db.get(InvoiceContract, billing_id)

        if not link or link.contract_id != contract_id:
            raise Exception(
                f"Invoice {invoice.invoice_number} is not a "
                f"{contract.name} invoice."
            )

        if link.claim_id:
            raise Exception(
                f"Invoice {invoice.invoice_number} is already in a claim."
            )

        if _money(invoice.total_amount) - _money(invoice.paid_amount) <= 0:
            raise Exception(
                f"Invoice {invoice.invoice_number} has nothing left to pay."
            )

        invoices.append((invoice, link))

    claim = Claim(
        contract_id=contract_id, claim_no=_next_claim_number(db),
        created_on=date.today(), status="open",
        notes=(notes or "").strip()[:200] or None, created_by=_who(),
    )

    db.add(claim)
    db.flush()

    for _invoice, link in invoices:
        link.claim_id = claim.id

    log_action(
        db, "CLAIM_CREATED", "claim", claim.id,
        f"{claim.claim_no} ({contract.name}): {len(invoices)} invoices"
    )

    db.commit()
    db.refresh(claim)

    return claim


def _claim_invoices(db, claim_id):

    return (
        db.query(Billing, Patient)
        .join(InvoiceContract, InvoiceContract.billing_id == Billing.id)
        .outerjoin(Patient, Patient.id == Billing.patient_id)
        .filter(InvoiceContract.claim_id == claim_id)
        .order_by(Billing.id).all()
    )


def get_claim(db, claim_id):

    require_permission("claims.manage")

    claim = db.get(Claim, claim_id)

    if not claim:
        raise Exception("This claim no longer exists.")

    contract = db.get(Contract, claim.contract_id)

    invoices = [_invoice_row(b, p) for b, p in _claim_invoices(db, claim_id)]

    return {
        "id": claim.id,
        "claim_no": claim.claim_no,
        "contract": contract.name if contract else "",
        "date": claim.created_on,
        "status": claim.status,
        "notes": claim.notes or "",
        "invoices": invoices,
        "total": sum((i["total"] for i in invoices), ZERO),
        "paid": sum((i["paid"] for i in invoices), ZERO),
        "balance": sum((i["balance"] for i in invoices), ZERO),
    }


def list_claims(db, contract_id=None):

    require_permission("claims.manage")

    query = (
        db.query(Claim, Contract)
        .join(Contract, Contract.id == Claim.contract_id)
        .order_by(Claim.id.desc())
    )

    if contract_id:
        query = query.filter(Claim.contract_id == contract_id)

    result = []

    for claim, contract in query.all():

        invoices = _claim_invoices(db, claim.id)

        total = sum((_money(b.total_amount) for b, _p in invoices), ZERO)
        paid = sum((_money(b.paid_amount) for b, _p in invoices), ZERO)

        result.append({
            "id": claim.id, "claim_no": claim.claim_no,
            "contract": contract.name, "date": claim.created_on,
            "status": claim.status, "count": len(invoices),
            "total": total, "paid": paid, "balance": total - paid,
        })

    return result


def _open_claim(db, claim_id):

    claim = db.query(Claim).filter(Claim.id == claim_id).with_for_update().first()

    if not claim:
        raise Exception("This claim no longer exists.")

    if claim.status != "open":
        raise Exception("This claim is closed.")

    return claim


@requires("claims.manage")
@db_write
def remove_from_claim(db, claim_id, billing_id):

    claim = _open_claim(db, claim_id)

    link = db.get(InvoiceContract, billing_id)

    if not link or link.claim_id != claim_id:
        raise Exception("This invoice is not in the claim.")

    has_payments = (
        db.query(ClaimPayment)
        .join(Payment, Payment.id == ClaimPayment.payment_id)
        .filter(ClaimPayment.claim_id == claim_id,
                Payment.billing_id == billing_id).first()
    )

    if has_payments:
        raise Exception(
            "Money was already collected on this invoice through the claim."
        )

    link.claim_id = None

    log_action(
        db, "CLAIM_INVOICE_REMOVED", "claim", claim_id,
        f"{claim.claim_no}: invoice {billing_id}"
    )

    db.commit()


@requires("claims.manage")
@db_write
def collect_claim(db, claim_id, amount, method, reference=""):

    """Money received for the whole claim, shared out oldest invoice first."""

    amount = _parse_amount(amount, "The amount")

    if method not in CLAIM_METHODS:
        raise Exception(
            "Claims are paid by bank transfer, card, Instapay or wallet, "
            "not cash."
        )

    claim = _open_claim(db, claim_id)

    lock(db, f"claim-{claim_id}")

    invoices = [b for b, _p in _claim_invoices(db, claim_id)]

    for invoice in invoices:
        _lock_invoice(db, invoice.id)

    due = sum(
        (_money(i.total_amount) - _paid_sum(db, i.id) for i in invoices),
        ZERO,
    )

    if amount > due:
        raise Exception(
            f"The amount is more than what is left on the claim "
            f"({due:,.2f} EGP)."
        )

    left = amount

    for invoice in invoices:

        if left <= 0:
            break

        balance = _money(invoice.total_amount) - _paid_sum(db, invoice.id)

        part = min(balance, left)

        if part <= 0:
            continue

        payment = Payment(
            billing_id=invoice.id,
            receipt_number=generate_receipt_number(db),
            amount=part,
            method=method,
            received_by=_who(),
            reference=(reference or "").strip()[:100] or None,
            note=f"Claim {claim.claim_no}",
        )

        db.add(payment)
        db.flush()

        db.add(ClaimPayment(payment_id=payment.id, claim_id=claim_id))

        recalculate_invoice(db, invoice)

        left -= part

    log_action(
        db, "CLAIM_COLLECTED", "claim", claim_id,
        f"{claim.claim_no}: {amount} {method}"
    )

    db.commit()


@requires("claims.manage")
@db_write
def close_claim(db, claim_id):

    claim = _open_claim(db, claim_id)

    claim.status = "closed"

    log_action(db, "CLAIM_CLOSED", "claim", claim_id, claim.claim_no)

    db.commit()


# ----------------------------------------------------------
# Money still owed, by contract
# ----------------------------------------------------------

def receivables(db):

    """[{name, count, balance}] of unpaid invoices, biggest first."""

    require_permission("accounts")

    names = {c.id: c.name for c in db.query(Contract).all()}

    links = {l.billing_id: l.contract_id for l in db.query(InvoiceContract)}

    totals = {}

    for invoice in (
        db.query(Billing)
        .filter(Billing.total_amount > Billing.paid_amount).all()
    ):
        name = names.get(links.get(invoice.id), PRIVATE) \
            if invoice.id in links else PRIVATE

        entry = totals.setdefault(name, {"name": name, "count": 0,
                                         "balance": ZERO})
        entry["count"] += 1
        entry["balance"] += (
            _money(invoice.total_amount) - _money(invoice.paid_amount))

    return sorted(totals.values(), key=lambda e: -e["balance"])
