-- Optional speed-ups for large databases (tens of thousands of patients).
-- Safe to run many times. Measured with data_engineering/loadtest.py:
-- see data_engineering/README.md for the before / after numbers.
--
-- A small clinic does not need these: PostgreSQL reads a few thousand rows
-- in a few milliseconds anyway. They matter when the history grows.
-- (pg_trgm ships with PostgreSQL; the database owner can enable it.)

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- exact lookups the program does all day
CREATE INDEX IF NOT EXISTS ix_patients_national_id
    ON patients (national_id);
CREATE INDEX IF NOT EXISTS ix_visits_patient_date
    ON visits (patient_id, visit_date DESC);
CREATE INDEX IF NOT EXISTS ix_visits_visit_date
    ON visits (visit_date);
CREATE INDEX IF NOT EXISTS ix_billing_patient_created
    ON billing (patient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_billing_visit
    ON billing (visit_id);
CREATE INDEX IF NOT EXISTS ix_billing_created
    ON billing (created_at);
CREATE INDEX IF NOT EXISTS ix_billing_items_billing
    ON billing_items (billing_id);
CREATE INDEX IF NOT EXISTS ix_appointments_doctor_date
    ON appointments (doctor_id, appointment_date);
CREATE INDEX IF NOT EXISTS ix_appointments_patient
    ON appointments (patient_id);

-- "contains" searches (ILIKE '%abc%') in the patient search box
CREATE INDEX IF NOT EXISTS ix_patients_first_name_trgm
    ON patients USING gin (first_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_patients_last_name_trgm
    ON patients USING gin (last_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_patients_phone_trgm
    ON patients USING gin (phone gin_trgm_ops);
