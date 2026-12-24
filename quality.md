# Data quality report

Generated 2026-12-23 07:09

Rows checked: patients 50,000, visits 90,873, billing 85,548, billing_items 119,335, payments 80,373

| Check | Severity | Table | Bad rows | Example ids |
|---|---|---|---:|---|
| duplicate_national_id | error | patients | 0 | - |
| dob_in_future | error | patients | 0 | - |
| visit_before_birth | error | visits | 0 | - |
| invoice_paid_mismatch | error | billing | 0 | - |
| invoice_total_mismatch | error | billing | 0 | - |
| invoice_negative_total | error | billing | 0 | - |
| invoice_patient_differs_from_visit | error | billing | 0 | - |
| line_total_mismatch | warning | billing_items | 0 | - |
| status_inconsistent | warning | billing | 0 | - |
| invoice_overpaid | warning | billing | 0 | - |
| payment_before_invoice | warning | payments | 0 | - |
| follow_up_before_visit | warning | visits | 0 | - |
| iop_out_of_range | warning | visits | 0 | - |
| bad_national_id_format | warning | patients | 0 | - |
| national_id_dob_mismatch | warning | patients | 0 | - |
| bad_phone | warning | patients | 0 | - |
| invoice_without_patient | warning | billing | 0 | - |
| visit_without_doctor | info | visits | 0 | - |
| visit_without_invoice | info | visits | 5,314 | 6, 54, 55, 66, 90 |

**0 checks with errors, 0 with warnings.**

## What each check means

- `duplicate_national_id` (error): Two or more patients share the same national id.
- `dob_in_future` (error): Date of birth is in the future.
- `visit_before_birth` (error): A visit is dated before the patient was born.
- `invoice_paid_mismatch` (error): paid_amount differs from the sum of the payments (refunds count as negative money).
- `invoice_total_mismatch` (error): total_amount differs from the sum of the invoice lines.
- `invoice_negative_total` (error): Invoice total is negative.
- `invoice_patient_differs_from_visit` (error): The invoice belongs to a different patient than its visit.
- `line_total_mismatch` (warning): quantity x unit_price differs from the line total.
- `status_inconsistent` (warning): Status Paid / Partial / Unpaid does not match the amounts.
- `invoice_overpaid` (warning): More money was received than the invoice total.
- `payment_before_invoice` (warning): A payment is dated more than a day before its invoice.
- `follow_up_before_visit` (warning): The follow-up date is before the visit itself.
- `iop_out_of_range` (warning): Eye pressure outside 3 - 70 mmHg (probably a typing error).
- `bad_national_id_format` (warning): National id is not 14 digits.
- `national_id_dob_mismatch` (warning): The birth date inside the national id differs from date_of_birth.
- `bad_phone` (warning): Phone is not an Egyptian mobile number (01[0125] + 8 digits).
- `invoice_without_patient` (warning): Invoice has no patient.
- `visit_without_doctor` (info): Visit has no doctor (the doctor may have been deleted).
- `visit_without_invoice` (info): Visit older than 2 days with no invoice.
