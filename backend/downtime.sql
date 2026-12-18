-- Local factory time, minute precision. A NULL end means unavailable until restored.
CREATE TABLE IF NOT EXISTS device_downtime (
 id INTEGER PRIMARY KEY,
 site_id INTEGER NOT NULL REFERENCES sites,
 scene TEXT NOT NULL,
 device TEXT NOT NULL,
 label TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('停机','备用')),
 start TEXT NOT NULL, end TEXT CHECK(end IS NULL OR end > start),
 reason TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users, stamp TEXT NOT NULL,
 restored_by INTEGER REFERENCES users, restored_at TEXT, restore_reason TEXT,
 void_by INTEGER REFERENCES users, void_at TEXT, void_reason TEXT,
 revision INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS device_downtime_window
 ON device_downtime(site_id,scene,start,end) WHERE void_at IS NULL;
