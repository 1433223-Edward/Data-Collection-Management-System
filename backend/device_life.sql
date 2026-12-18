-- Cloud client IDs are distinct from local host / asset IDs.
CREATE TABLE IF NOT EXISTS device_changes(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites,
 scene TEXT NOT NULL, device TEXT NOT NULL, label TEXT NOT NULL,
 part TEXT NOT NULL, day TEXT NOT NULL, phase TEXT NOT NULL, serial TEXT NOT NULL,
 reason TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users, stamp TEXT NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1, void INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS device_change_slot
 ON device_changes(site_id,scene,device,part,day,phase) WHERE void=0;
