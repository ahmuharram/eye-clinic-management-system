from backend.models.user import User
from backend.models.patient import Patient
from backend.models.visit import Visit
from backend.models.doctor import Doctor
from backend.models.appointment import Appointment
from backend.models.supplier import Supplier
from backend.models.prescription_item import PrescriptionItem
from backend.models.clinic_info import ClinicInfo
from backend.models.service_price import ServicePrice
from backend.models.inventory_transaction import InventoryTransaction
from backend.models.doctor_schedule import DoctorSchedule, DoctorTimeOff
from backend.models.billing import Billing
from backend.models.billing_item import BillingItem
from .clinic_settings import ClinicSettings
from backend.models.inventory import (
    InventoryCategory,
    InventoryItem
)
from backend.models.audit_log import AuditLog

# Every other model module. Importing a module is enough to register its
# tables, so a fresh database gets ALL of them from create_tables.py.
from backend.models import accounts  # noqa: F401
from backend.models import batch16  # noqa: F401
from backend.models import batch18  # noqa: F401
from backend.models import contracts  # noqa: F401
from backend.models import doctor_finance  # noqa: F401
from backend.models import inventory_batch  # noqa: F401
from backend.models import legacy  # noqa: F401
from backend.models import patient_file  # noqa: F401
from backend.models import payment  # noqa: F401
from backend.models import waiting_entry  # noqa: F401