PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS permission (
    contact TEXT PRIMARY KEY,
    revision INTEGER NOT NULL CHECK(revision>0),
    allowed INTEGER NOT NULL CHECK(allowed IN (0,1))
);
CREATE TABLE IF NOT EXISTS message (
    id TEXT PRIMARY KEY,
    contact TEXT NOT NULL,
    reference TEXT NOT NULL,
    template TEXT NOT NULL CHECK(template IN ('pickup','appointment','delivery')),
    state TEXT NOT NULL CHECK(state IN
      ('waiting','ready','retry','accepted','cancelled','blocked','expired','failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    due INTEGER NOT NULL,
    expires INTEGER NOT NULL,
    UNIQUE(contact,reference,template)
);
CREATE INDEX IF NOT EXISTS due_queue ON message(state,due);
CREATE TABLE IF NOT EXISTS event (
    id TEXT PRIMARY KEY,
    canonical TEXT NOT NULL,
    response TEXT NOT NULL,
    received INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY,
    at INTEGER NOT NULL,
    target TEXT NOT NULL,
    action TEXT NOT NULL
);
-- A local sink standing in for the final delivery provider. No network.
CREATE TABLE IF NOT EXISTS receipt (
    message_id TEXT PRIMARY KEY REFERENCES message(id),
    accepted INTEGER NOT NULL
);
