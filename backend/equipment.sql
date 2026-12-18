-- Cloud IDs can replace local IDs on first sync. Bind a kit to the site's
-- normalized device number so its health and log survive the transition.
CREATE TABLE IF NOT EXISTS equipment_kits (
 site_id INTEGER NOT NULL REFERENCES sites,
 scene TEXT NOT NULL,
 number TEXT NOT NULL,
 parts TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision > 0),
 updated TEXT NOT NULL,
 PRIMARY KEY(site_id, scene, number)
);

-- Device enrollment is local to a site, like the devices table. A later
-- inspection must not move the date on which capacity first became available.
CREATE TABLE IF NOT EXISTS equipment_commissions (
 device_id INTEGER PRIMARY KEY REFERENCES devices,
 day TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS equipment_log (
 id INTEGER PRIMARY KEY,
 site_id INTEGER NOT NULL REFERENCES sites,
 scene TEXT NOT NULL,
 number TEXT NOT NULL,
 device TEXT NOT NULL,
 name TEXT NOT NULL,
 component TEXT NOT NULL,
 action TEXT NOT NULL,
 reason TEXT NOT NULL,
 before TEXT NOT NULL,
 after TEXT NOT NULL,
 actor INTEGER NOT NULL REFERENCES users,
 stamp TEXT NOT NULL,
 revision INTEGER NOT NULL,
 FOREIGN KEY (site_id,scene,number) REFERENCES equipment_kits(site_id,scene,number)
);
CREATE INDEX IF NOT EXISTS equipment_log_scope ON equipment_log(site_id, scene, id);
