PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS migration_run (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset TEXT NOT NULL CHECK (dataset IN ('training', 'visits')),
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    raw_rows INTEGER NOT NULL DEFAULT 0,
    accepted_rows INTEGER NOT NULL DEFAULT 0,
    rejected_rows INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    reference_date TEXT,
    source_files TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS migration_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES migration_run(run_id) ON DELETE CASCADE,
    dataset TEXT NOT NULL CHECK (dataset IN ('training', 'visits')),
    source_file TEXT NOT NULL,
    line_number INTEGER NOT NULL,
    record_id TEXT NOT NULL DEFAULT '',
    rule_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    raw_row TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_migration_log_run ON migration_log(run_id);
CREATE INDEX IF NOT EXISTS idx_migration_log_rule ON migration_log(dataset, rule_id);

CREATE TABLE IF NOT EXISTS employee (
    employee_id TEXT PRIMARY KEY,
    department TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS training_record (
    record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT NOT NULL REFERENCES employee(employee_id),
    course TEXT NOT NULL,
    version TEXT NOT NULL,
    due_date TEXT NOT NULL,
    completed TEXT NOT NULL CHECK (completed IN ('Y', 'N')),
    source_line INTEGER NOT NULL,
    UNIQUE (employee_id, course, version)
);

CREATE INDEX IF NOT EXISTS idx_training_employee ON training_record(employee_id);
CREATE INDEX IF NOT EXISTS idx_training_due ON training_record(due_date);

CREATE TABLE IF NOT EXISTS hcp (
    hcp_id TEXT PRIMARY KEY,
    hcp_name TEXT NOT NULL,
    hospital TEXT NOT NULL,
    specialty TEXT NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('A', 'B', 'C'))
);

CREATE TABLE IF NOT EXISTS rep (
    rep_id TEXT PRIMARY KEY,
    rep_name TEXT NOT NULL,
    region TEXT NOT NULL CHECK (region IN ('华东', '华南', '华北', '西南')),
    hire_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS visit (
    visit_id TEXT PRIMARY KEY,
    rep_id TEXT NOT NULL REFERENCES rep(rep_id),
    hcp_id TEXT NOT NULL REFERENCES hcp(hcp_id),
    visit_date TEXT NOT NULL,
    visit_type TEXT NOT NULL CHECK (visit_type IN ('拜访', '电话', '会议')),
    duration_min INTEGER NOT NULL CHECK (duration_min BETWEEN 5 AND 240)
);

CREATE INDEX IF NOT EXISTS idx_visit_rep ON visit(rep_id);
CREATE INDEX IF NOT EXISTS idx_visit_hcp ON visit(hcp_id);
CREATE INDEX IF NOT EXISTS idx_visit_date ON visit(visit_date);
