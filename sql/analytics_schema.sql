-- Analytics warehouse for the eye clinic (star schema).
-- Safe to run many times: every statement is idempotent.
-- Run it in pgAdmin (Query Tool) or with:  python -m data_engineering.warehouse init
--
-- Privacy: the warehouse holds NO names, phone numbers, addresses or
-- national ids of patients. Patients are only a numeric id, gender,
-- birth year and dates. Doctors (staff) keep their name.

CREATE SCHEMA IF NOT EXISTS analytics;

-- One row per warehouse load: what was read, what was written, whether the
-- totals match the source afterwards.
CREATE TABLE IF NOT EXISTS analytics.etl_run (
    run_id         bigserial PRIMARY KEY,
    mode           text        NOT NULL,           -- 'incremental' or 'full'
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz,
    source_cutoff  timestamptz NOT NULL,           -- source rows up to here were read
    since          timestamptz,                    -- start of the reload window (NULL = everything)
    status         text        NOT NULL DEFAULT 'running',   -- running / ok / warn / failed
    rows_loaded    jsonb,
    reconciliation jsonb,
    message        text
);

-- ---------------------------------------------------------------- dimensions
CREATE TABLE IF NOT EXISTS analytics.dim_date (
    date_key    integer PRIMARY KEY,               -- 20261223
    full_date   date    NOT NULL UNIQUE,
    year        integer NOT NULL,
    quarter     integer NOT NULL,
    month       integer NOT NULL,
    month_name  text    NOT NULL,
    day         integer NOT NULL,
    iso_week    integer NOT NULL,
    day_of_week integer NOT NULL,                  -- 1 = Monday
    day_name    text    NOT NULL,
    is_weekend  boolean NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.dim_doctor (
    doctor_id   integer PRIMARY KEY,
    doctor_code text,
    doctor_name text    NOT NULL,
    specialty   text,
    active      boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS analytics.dim_patient (
    patient_id       integer PRIMARY KEY,
    gender           text,
    birth_year       integer,
    registered_date  date,
    first_visit_ts   timestamptz
);

CREATE TABLE IF NOT EXISTS analytics.dim_service (
    service_key  serial PRIMARY KEY,
    service_name text NOT NULL UNIQUE,             -- lower-case, trimmed
    category     text
);

-- --------------------------------------------------------------------- facts
CREATE TABLE IF NOT EXISTS analytics.fact_visit (
    visit_id       integer PRIMARY KEY,
    date_key       integer NOT NULL REFERENCES analytics.dim_date,
    visit_ts       timestamptz NOT NULL,
    patient_id     integer NOT NULL REFERENCES analytics.dim_patient,
    doctor_id      integer REFERENCES analytics.dim_doctor,
    age_at_visit   integer,
    age_band       text,
    diagnosis      text,
    is_first_visit boolean NOT NULL,
    has_follow_up  boolean NOT NULL,
    iop_od         numeric(4,1),
    iop_os         numeric(4,1)
);

CREATE TABLE IF NOT EXISTS analytics.fact_invoice (
    invoice_id     integer PRIMARY KEY,
    invoice_number text,
    date_key       integer NOT NULL REFERENCES analytics.dim_date,
    created_at     timestamptz NOT NULL,
    patient_id     integer REFERENCES analytics.dim_patient,
    visit_id       integer,
    doctor_id      integer REFERENCES analytics.dim_doctor,
    total_amount   numeric(12,2) NOT NULL,
    paid_amount    numeric(12,2) NOT NULL,
    balance        numeric(12,2) NOT NULL,          -- total - paid
    payment_status text,
    line_count     integer NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.fact_invoice_line (
    item_id     integer PRIMARY KEY,
    invoice_id  integer NOT NULL,
    date_key    integer NOT NULL REFERENCES analytics.dim_date,
    service_key integer NOT NULL REFERENCES analytics.dim_service,
    quantity    integer,
    unit_price  numeric(12,2),
    total_price numeric(12,2)
);

CREATE TABLE IF NOT EXISTS analytics.fact_payment (
    payment_id integer PRIMARY KEY,
    invoice_id integer NOT NULL,
    date_key   integer NOT NULL REFERENCES analytics.dim_date,
    paid_at    timestamptz NOT NULL,
    patient_id integer REFERENCES analytics.dim_patient,
    doctor_id  integer REFERENCES analytics.dim_doctor,
    amount     numeric(12,2) NOT NULL,
    method     text,
    is_refund  boolean NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_fact_visit_date      ON analytics.fact_visit (date_key);
CREATE INDEX IF NOT EXISTS ix_fact_visit_patient   ON analytics.fact_visit (patient_id);
CREATE INDEX IF NOT EXISTS ix_fact_visit_doctor    ON analytics.fact_visit (doctor_id);
CREATE INDEX IF NOT EXISTS ix_fact_invoice_date    ON analytics.fact_invoice (date_key);
CREATE INDEX IF NOT EXISTS ix_fact_invoice_patient ON analytics.fact_invoice (patient_id);
CREATE INDEX IF NOT EXISTS ix_fact_invoice_doctor  ON analytics.fact_invoice (doctor_id);
CREATE INDEX IF NOT EXISTS ix_fact_line_invoice    ON analytics.fact_invoice_line (invoice_id);
CREATE INDEX IF NOT EXISTS ix_fact_line_service    ON analytics.fact_invoice_line (service_key);
CREATE INDEX IF NOT EXISTS ix_fact_payment_date    ON analytics.fact_payment (date_key);
CREATE INDEX IF NOT EXISTS ix_fact_payment_invoice ON analytics.fact_payment (invoice_id);

-- -------------------------------------------------------------------- views
-- Ready-made answers for a dashboard (money in the clinic's currency).

CREATE OR REPLACE VIEW analytics.v_daily_revenue AS
SELECT d.full_date,
       COALESCE(SUM(p.amount) FILTER (WHERE NOT p.is_refund), 0) AS collected,
       COALESCE(-SUM(p.amount) FILTER (WHERE p.is_refund), 0)    AS refunded,
       COALESCE(SUM(p.amount), 0)                                AS net_collected,
       COUNT(p.payment_id)                                       AS payment_count
FROM analytics.dim_date d
JOIN analytics.fact_payment p ON p.date_key = d.date_key
GROUP BY d.full_date;

CREATE OR REPLACE VIEW analytics.v_monthly_by_doctor AS
SELECT d.year, d.month,
       COALESCE(doc.doctor_name, '(no doctor)') AS doctor_name,
       COUNT(DISTINCT i.invoice_id)             AS invoices,
       SUM(i.total_amount)                      AS invoiced,
       SUM(i.paid_amount)                       AS collected,
       SUM(i.balance)                           AS outstanding
FROM analytics.fact_invoice i
JOIN analytics.dim_date d ON d.date_key = i.date_key
LEFT JOIN analytics.dim_doctor doc ON doc.doctor_id = i.doctor_id
GROUP BY d.year, d.month, doc.doctor_name;

CREATE OR REPLACE VIEW analytics.v_top_services AS
SELECT s.service_name,
       COALESCE(s.category, 'Other')  AS category,
       COUNT(*)                       AS lines,
       SUM(l.quantity)                AS quantity,
       SUM(l.total_price)             AS revenue
FROM analytics.fact_invoice_line l
JOIN analytics.dim_service s ON s.service_key = l.service_key
GROUP BY s.service_name, s.category;

CREATE OR REPLACE VIEW analytics.v_outstanding_balances AS
SELECT i.invoice_id, i.invoice_number, i.patient_id, i.created_at,
       i.total_amount, i.paid_amount, i.balance, i.payment_status,
       (CURRENT_DATE - i.created_at::date) AS days_open
FROM analytics.fact_invoice i
WHERE i.balance > 0;

CREATE OR REPLACE VIEW analytics.v_visits_by_age_and_diagnosis AS
SELECT d.year, v.age_band, COALESCE(v.diagnosis, '(none)') AS diagnosis,
       COUNT(*) AS visits,
       COUNT(DISTINCT v.patient_id) AS patients
FROM analytics.fact_visit v
JOIN analytics.dim_date d ON d.date_key = v.date_key
GROUP BY d.year, v.age_band, v.diagnosis;
