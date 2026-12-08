CREATE TABLE customers (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL
);

INSERT INTO customers
VALUES ('customer_001', 'active');

CREATE TABLE audit_events (
    id BIGSERIAL PRIMARY KEY,
    tool_name TEXT NOT NULL,
    decision TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE ROLE gateway_user
WITH LOGIN PASSWORD 'lab_password';

REVOKE CREATE ON SCHEMA public FROM PUBLIC;

GRANT USAGE ON SCHEMA public
TO gateway_user;

GRANT SELECT ON customers
TO gateway_user;

GRANT INSERT ON audit_events
TO gateway_user;

GRANT USAGE ON SEQUENCE audit_events_id_seq
TO gateway_user;