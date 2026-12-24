"""
Who may do what.

There are two kinds of permission names:

  * page names    ("patients", "doctors", ...)  -> may OPEN that page
  * action names  ("patients.edit", ...)        -> may DO that action

To add a permission: add it to PERMISSIONS below first (a typo anywhere
else stops the app at start-up instead of silently locking people out),
then give it to the roles that need it in ROLE_PERMISSIONS.
"""

PERMISSIONS = {

    # ---------- pages (may open) ----------

    "dashboard": "Open the dashboard",
    "patients": "Open the patients page",
    "doctors": "Open the doctors page",
    "appointments": "Open the appointments page",
    "waiting": "Open the waiting room page",
    "inventory": "Open the inventory page",
    "transactions": "Open the inventory transactions page",
    "suppliers": "Open the suppliers page",
    "billing": "Open the billing page",
    "reports": "Open the reports page",
    "users": "Open the users page",
    "settings": "Open the settings page",
    "staff": "Open the staff check-in / check-out screen",

    # ---------- patients ----------

    "patients.create": "Register new patients",
    "patients.edit": "Edit patient details",
    "patients.delete": "Delete patients",

    # ---------- visits (medical history) ----------

    "visits.view": "See a patient's visit history",
    "visits.create": "Record patient visits",

    # ---------- doctors ----------

    "doctors.create": "Add new doctors",
    "doctors.edit": "Edit a doctor's details",
    "doctors.deactivate": "Activate or deactivate doctors",
    "schedules.edit": "Edit doctor schedules and time off",

    # ---------- inventory ----------

    "inventory.create": "Add inventory items and categories",
    "inventory.edit": "Edit inventory item details",
    "inventory.stock_in": "Add stock",
    "inventory.stock_out": "Remove stock",

    # ---------- reports ----------

    "reports.revenue": "Run revenue reports",
    "reports.inventory": "Run low-stock and top-selling reports",
    "reports.clinical": "Run doctor and patient statistics",

    # ---------- settings ----------

    "settings.backup": "Back up the database",
    "settings.restore": "Restore the database",
    "settings.clinic": "Edit the clinic name, address and print details",

    # ---------- audit ----------

    "audit": "Open the audit log page",

    # ---------- dashboard sections ----------

    "dashboard.clinical": "See patient, doctor and appointment figures",
    "dashboard.finance": "See revenue and unpaid bills",
    "dashboard.inventory": "See low-stock figures",

    # ---------- billing ----------

    "billing.create": "Create invoices",
    "billing.edit": "Add items to unpaid invoices",
    "billing.pay": "Change an invoice's payment status",
    "prices.manage": "Edit the service price list",
    "billing.discount": "Give discounts on invoices",
    "payments.refund": "Refund money to a patient",
    "cash.close": "See the daily cash closing report",
    "doctors.rates": "Set doctor percentages and packages",
    "doctors.earnings": "See doctor statements and balances",
    "doctors.adjust": "Add extra amounts to a doctor's account",
    "drawer": "Open the cash drawer page",
    "drawer.pay_doctor": "Pay doctors out of the cash drawer",
    "drawer.handover": "Hand the cash drawer over to the safe",
    "accounts": "Open the accounts page (journal, expenses, salaries, reports)",
    "accounts.manage": "Add expenses, employees and pay salaries",
    "attendance.record": "Check employees in and out",
    "attendance.pins": "Set employees' check-in PINs",
    "contracts.manage": "Edit contract types and contract prices",
    "claims.manage": "Create claims and collect them",
    "files.view": "Open patient files (ID cards, X-rays...)",
    "files.upload": "Add files to a patient",
    "files.delete": "Delete patient files",
    "labels.print": "Print patient barcode labels",
    "reminders": "Send WhatsApp appointment reminders",
    "patients.archive": "Archive and restore patients",
    "import.legacy": "Import the old system's data",

    # ---------- suppliers ----------

    "suppliers.create": "Add suppliers",
    "suppliers.edit": "Edit supplier details",

    # ---------- appointments ----------

    "appointments.create": "Book appointments",
    "appointments.edit": "Change or cancel appointments",
    "appointments.delete": "Delete appointments",
    "waiting.checkin": "Check patients in and remove them from the queue",
    "waiting.serve": "Call patients in and finish consultations",
}


ALL_PERMISSIONS = frozenset(PERMISSIONS)


ROLE_PERMISSIONS = {

    # The administrator can do everything, including anything added later.
    "Administrator": set(ALL_PERMISSIONS),

    "Doctor": {
        "dashboard",
        "settings",
        "patients",
        "appointments",
        "waiting",
        "reports",

        "waiting.serve",
        "patients.edit",
        "visits.view",
        "visits.create",
        "files.view",
        "files.upload",
        "appointments.edit",
        "dashboard.clinical",
        "reports.clinical"
    },

    "Receptionist": {
        "dashboard",
        "settings",
        "patients",
        "appointments",
        "waiting",
        "billing",
        "doctors",
        "staff",

        "waiting.checkin",
        "waiting.serve",
        "patients.create",
        "patients.edit",
        "files.view",
        "files.upload",
        "files.delete",
        "labels.print",
        "reminders",
        "appointments.create",
        "appointments.edit",
        "schedules.edit",
        "billing.create",
        "billing.edit",
        "billing.pay",
        "cash.close",
        "drawer",
        "drawer.pay_doctor",
        "drawer.handover",
        "doctors.earnings",
        "doctors.adjust",
        "dashboard.clinical"
    },

    "Inventory Manager": {
        "dashboard",
        "settings",
        "inventory",
        "transactions",
        "suppliers",

        "inventory.create",
        "inventory.edit",
        "inventory.stock_in",
        "inventory.stock_out",
        "suppliers.create",
        "suppliers.edit",
        "dashboard.inventory",
        "reports",
        "reports.inventory"
    },

    "Accountant": {
        "dashboard",
        "staff",
        "settings",
        "billing",
        "reports",
        "billing.pay",
        "prices.manage",
        "billing.discount",
        "payments.refund",
        "cash.close",
        "drawer",
        "drawer.pay_doctor",
        "drawer.handover",
        "accounts",
        "accounts.manage",
        "attendance.record",
        "contracts.manage",
        "claims.manage",
        "doctors.earnings",
        "doctors.adjust",
        "dashboard.finance",
        "reports.revenue"
    }
}


# Stop the app at start-up if a role uses a name that does not exist.

for _role, _permissions in ROLE_PERMISSIONS.items():

    _unknown = _permissions - ALL_PERMISSIONS

    if _unknown:

        raise ValueError(
            f"Role '{_role}' uses unknown permission(s): "
            f"{sorted(_unknown)}"
        )


def has_permission(role, permission):
    permissions = ROLE_PERMISSIONS.get(role, set())
    return permission in permissions
