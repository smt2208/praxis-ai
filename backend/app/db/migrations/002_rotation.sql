CREATE TABLE used_refresh_tokens (
    digest text PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES sessions ON DELETE CASCADE
);
CREATE INDEX used_refresh_session ON used_refresh_tokens(session_id);
