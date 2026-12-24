from decimal import Decimal

import pytest

from backend.models.patient import Patient
from backend.models.service_price import ServicePrice
from backend.services.billing_service import add_invoice_item, create_invoice
from backend.services.contract_service import (
    add_contract, claim_candidates, close_claim, collect_claim,
    create_claim, get_claim, get_contract_price, get_invoice_contract,
    list_claims, list_contract_prices, list_contracts, receivables,
    remove_from_claim, set_contract_price, set_invoice_contract,
    update_contract,
)
from backend.services.payment_service import add_payment


@pytest.fixture()
def w(db, login_as):
    login_as("Administrator")
    patient = Patient(patient_code="P1", first_name="Sara", last_name="A", phone="1")
    cataract = ServicePrice(name="Cataract", category="Surgery", price=5000)
    db.add_all([patient, cataract]); db.commit()
    insurer = add_contract(db, "Insurer")
    return db, patient, cataract, insurer


def contract_invoice(db, patient, contract, amount):
    inv = create_invoice(db, patient.id, None)
    add_invoice_item(db, inv.id, "Cataract", 1, amount)
    set_invoice_contract(db, inv.id, contract.id)
    return inv


def test_contract_crud(w):
    db, _p, _s, insurer = w
    with pytest.raises(Exception, match="already exists"):
        add_contract(db, "insurer")
    with pytest.raises(Exception):
        add_contract(db, " ")
    other = add_contract(db, "Company")
    with pytest.raises(Exception, match="already exists"):
        update_contract(db, other.id, "INSURER", True)
    update_contract(db, other.id, "Company X", False)
    assert [c.name for c in list_contracts(db)] == ["Company X", "Insurer"]


def test_contract_prices(w):
    db, patient, cataract, insurer = w
    set_contract_price(db, insurer.id, cataract.id, "3500")
    assert list_contract_prices(db, insurer.id)[0]["price"] == 3500
    inv = create_invoice(db, patient.id, None)
    assert get_contract_price(db, inv.id, cataract.id) is None   # private
    set_invoice_contract(db, inv.id, insurer.id)
    assert get_contract_price(db, inv.id, cataract.id) == Decimal("3500.00")
    set_contract_price(db, insurer.id, cataract.id, "")
    assert get_contract_price(db, inv.id, cataract.id) is None
    for bad in ("abc", "-1"):
        with pytest.raises(Exception):
            set_contract_price(db, insurer.id, cataract.id, bad)
    set_contract_price(db, insurer.id, cataract.id, "0")
    assert get_contract_price(db, inv.id, cataract.id) == 0


def test_invoice_contract_rules(w, login_as):
    db, patient, _s, insurer = w
    inv = create_invoice(db, patient.id, None)
    assert get_invoice_contract(db, inv.id) == (None, "", None)
    set_invoice_contract(db, inv.id, insurer.id)
    assert get_invoice_contract(db, inv.id)[1] == "Insurer"
    update_contract(db, insurer.id, "Insurer", False)
    with pytest.raises(Exception, match="active"):
        set_invoice_contract(db, inv.id, insurer.id)
    set_invoice_contract(db, inv.id, None)
    assert get_invoice_contract(db, inv.id)[0] is None
    login_as("Doctor")
    with pytest.raises(Exception):
        set_invoice_contract(db, inv.id, None)


def test_claim_lifecycle(w):
    db, patient, _s, insurer = w
    a = contract_invoice(db, patient, insurer, 1000)
    b = contract_invoice(db, patient, insurer, 2000)
    private = create_invoice(db, patient.id, None)
    add_invoice_item(db, private.id, "Cataract", 1, 500)

    assert [c["number"] for c in claim_candidates(db, insurer.id)] == \
        [a.invoice_number, b.invoice_number]

    claim = create_claim(db, insurer.id, [a.id, b.id], "Dec")
    assert claim.claim_no.endswith("-0001")
    assert claim_candidates(db, insurer.id) == []
    with pytest.raises(Exception, match="in a claim"):
        set_invoice_contract(db, a.id, None)
    with pytest.raises(Exception, match="already in a claim"):
        create_claim(db, insurer.id, [a.id])

    info = get_claim(db, claim.id)
    assert (info["total"], info["balance"]) == (3000, 3000)

    collect_claim(db, claim.id, 1500, "Bank transfer", "TR1")
    info = get_claim(db, claim.id)
    assert info["paid"] == 1500
    assert [i["paid"] for i in info["invoices"]] == [1000, 500]
    assert [i["status"] for i in info["invoices"]] == ["Paid", "Partial"]

    with pytest.raises(Exception, match="more than what is left"):
        collect_claim(db, claim.id, 1500.01, "Card")
    with pytest.raises(Exception, match="not cash"):
        collect_claim(db, claim.id, 10, "Cash")
    with pytest.raises(Exception):
        collect_claim(db, claim.id, 0, "Card")
    with pytest.raises(Exception, match="already collected"):
        remove_from_claim(db, claim.id, a.id)

    collect_claim(db, claim.id, 1500, "Bank transfer")
    assert get_claim(db, claim.id)["balance"] == 0
    close_claim(db, claim.id)
    with pytest.raises(Exception, match="closed"):
        collect_claim(db, claim.id, 1, "Card")
    assert list_claims(db)[0]["status"] == "closed"


def test_claim_rules(w):
    db, patient, _s, insurer = w
    other = add_contract(db, "Other")
    a = contract_invoice(db, patient, insurer, 1000)
    empty = create_invoice(db, patient.id, None)
    set_invoice_contract(db, empty.id, insurer.id)
    private = create_invoice(db, patient.id, None)
    add_invoice_item(db, private.id, "Cataract", 1, 100)

    for ids in ([], [private.id], [empty.id]):
        with pytest.raises(Exception):
            create_claim(db, insurer.id, ids)
    with pytest.raises(Exception, match="not a"):
        create_claim(db, other.id, [a.id])

    claim = create_claim(db, insurer.id, [a.id])
    remove_from_claim(db, claim.id, a.id)
    assert len(claim_candidates(db, insurer.id)) == 1
    with pytest.raises(Exception, match="not in the claim"):
        remove_from_claim(db, claim.id, a.id)


def test_paid_invoice_leaves_candidates(w):
    db, patient, _s, insurer = w
    a = contract_invoice(db, patient, insurer, 1000)
    add_payment(db, a.id, 1000, "Cash")
    assert claim_candidates(db, insurer.id) == []


def test_receivables_by_contract(w):
    db, patient, _s, insurer = w
    contract_invoice(db, patient, insurer, 1000)
    p = create_invoice(db, patient.id, None)
    add_invoice_item(db, p.id, "Cataract", 1, 300)
    r = {e["name"]: e for e in receivables(db)}
    assert r["Insurer"]["balance"] == 1000
    assert r["Private (no contract)"]["balance"] == 300


def test_roles(w, login_as):
    db, patient, _s, insurer = w
    login_as("Receptionist")
    with pytest.raises(Exception):
        add_contract(db, "X")
    with pytest.raises(Exception):
        claim_candidates(db, insurer.id)
    login_as("Accountant")
    add_contract(db, "Y")
