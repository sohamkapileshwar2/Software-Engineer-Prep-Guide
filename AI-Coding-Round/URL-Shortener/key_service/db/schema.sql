CREATE TABLE IF NOT EXISTS keys (
    unique_key char(7) PRIMARY KEY,
    used       boolean NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_keys_unused ON keys (unique_key) WHERE used = FALSE;
