# Query load test

Generated 2026-12-23 07:10

Rows: patients 50,000, visits 90,873, billing 85,548, billing_items 119,335, payments 80,373, appointments 90,873

| Query | Median ms | p95 ms | Rows returned | Reads whole table |
|---|---:|---:|---:|---|
| patients: list all (Patients page opens) | 206.25 | 237.66 | 50,000 | - |
| patients: search by name (contains) | 73.63 | 99.0 | 1,729 | patients |
| patients: search by phone (contains) | 51.24 | 56.7 | 7 | patients |
| patients: find by national id | 7.9 | 9.41 | 1 | patients |
| patient: visit history | 9.31 | 10.89 | 6 | visits |
| patient: invoices | 6.78 | 8.65 | 4 | billing |
| invoice: lines and payments | 11.0 | 12.69 | 3 | billing_items |
| revenue: one day (cash drawer) | 0.86 | 1.14 | 5 | - |
| revenue: one month by doctor | 43.12 | 55.26 | 8 | billing, visits |
| billing: unpaid and partial invoices | 71.53 | 125.51 | 17,162 | billing, patients |
| dashboard: visits in one day | 13.34 | 33.09 | 1 | visits |
| appointments: one doctor, one day | 7.72 | 8.4 | 22 | appointments |
