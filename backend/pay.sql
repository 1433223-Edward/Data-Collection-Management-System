CREATE TABLE IF NOT EXISTS payroll_rules (
 id INTEGER PRIMARY KEY, site_id INTEGER REFERENCES sites(id), version TEXT NOT NULL, since TEXT NOT NULL,
 config TEXT NOT NULL, author INTEGER REFERENCES users(id), created TEXT, UNIQUE(site_id,version));
CREATE TABLE IF NOT EXISTS import_batches (
 id INTEGER PRIMARY KEY, site_id INTEGER REFERENCES sites(id), filename TEXT, digest TEXT, original BLOB,
 actor INTEGER REFERENCES users(id), created TEXT, items INTEGER, revoked TEXT, source TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS active_import ON import_batches(site_id,digest) WHERE revoked IS NULL;
CREATE TABLE IF NOT EXISTS import_entries (
 batch_id INTEGER REFERENCES import_batches(id), site_id INTEGER REFERENCES sites(id), user_id INTEGER REFERENCES users(id),
 day TEXT, source TEXT, payload TEXT, PRIMARY KEY(batch_id,user_id,day,source));
CREATE INDEX IF NOT EXISTS entry_day ON import_entries(site_id,user_id,day,source,batch_id);
CREATE TABLE IF NOT EXISTS quality (
 id INTEGER PRIMARY KEY, site_id INTEGER REFERENCES sites(id), user_id INTEGER REFERENCES users(id),
 day TEXT, device_id INTEGER REFERENCES devices(id), task_id INTEGER REFERENCES tasks(id),
 uploaded REAL, recorded REAL, strict REAL, ignored REAL, pending INTEGER, reason TEXT, line INTEGER, batch_id INTEGER REFERENCES import_batches(id),
 precise TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS quality_day ON quality(site_id,day,user_id);
CREATE TABLE IF NOT EXISTS payroll (
 id INTEGER PRIMARY KEY, site_id INTEGER REFERENCES sites(id), user_id INTEGER REFERENCES users(id),day TEXT,
 total TEXT,plan_a TEXT,plan_b TEXT,base TEXT,bonus TEXT,performance TEXT,version TEXT,status TEXT,
 snapshot TEXT,extra TEXT,updated TEXT, UNIQUE(site_id,user_id,day));
CREATE INDEX IF NOT EXISTS payroll_day ON payroll(site_id,day);
CREATE TABLE IF NOT EXISTS payroll_adjustments (
 id INTEGER PRIMARY KEY, site_id INTEGER REFERENCES sites(id), payroll_id INTEGER REFERENCES payroll(id), actor INTEGER REFERENCES users(id),
 delta TEXT, reason TEXT,created TEXT,settled TEXT, stamp TEXT, UNIQUE(site_id,stamp));
CREATE TABLE IF NOT EXISTS payroll_settlements (
 id INTEGER PRIMARY KEY, site_id INTEGER REFERENCES sites(id), payroll_id INTEGER UNIQUE REFERENCES payroll(id),
 actor INTEGER REFERENCES users(id),snapshot TEXT,created TEXT);
CREATE TABLE IF NOT EXISTS payroll_history (
 id INTEGER PRIMARY KEY, site_id INTEGER REFERENCES sites(id), payroll_id INTEGER REFERENCES payroll(id),
 snapshot TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS device_imports (
 site_id INTEGER REFERENCES sites(id), batch_id INTEGER REFERENCES import_batches(id), day TEXT, device TEXT, uploaded TEXT,
 strict TEXT, ignored TEXT, pending INTEGER, PRIMARY KEY(batch_id,day,device));

