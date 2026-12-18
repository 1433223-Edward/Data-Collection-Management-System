CREATE TABLE IF NOT EXISTS devices(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites, name TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT '运行', scenarios TEXT NOT NULL DEFAULT '',
 UNIQUE(site_id,name)
);
CREATE TABLE IF NOT EXISTS maintenance(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites,
 device_id INTEGER NOT NULL REFERENCES devices, day TEXT NOT NULL,
 start INTEGER NOT NULL, end INTEGER NOT NULL, reason TEXT NOT NULL,
 CHECK(start>=0 AND end<=1440 AND start<end), UNIQUE(device_id, day,start,end)
);
CREATE INDEX IF NOT EXISTS maintenance_dates ON maintenance(site_id, day);
CREATE TABLE IF NOT EXISTS assets(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites, name TEXT NOT NULL,
 serial TEXT NOT NULL, category TEXT NOT NULL, batch TEXT NOT NULL,
 side TEXT NOT NULL, device_id INTEGER REFERENCES devices, status TEXT NOT NULL,
 location TEXT NOT NULL, keeper TEXT NOT NULL, received TEXT NOT NULL,
 notes TEXT NOT NULL, hours REAL NOT NULL DEFAULT 0, faults INTEGER NOT NULL DEFAULT 0,
 UNIQUE(site_id,serial)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_glove_per_side ON assets(device_id,side)
 WHERE side IN ('左','右') AND device_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS asset_movements(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites,
 asset_id INTEGER NOT NULL REFERENCES assets, actor INTEGER REFERENCES users,
 created_at TEXT NOT NULL, device_id INTEGER REFERENCES devices, status TEXT NOT NULL,
 location TEXT NOT NULL, keeper TEXT NOT NULL, action TEXT NOT NULL, reason TEXT NOT NULL,
 change INTEGER NOT NULL CHECK(change IN (-1,0,1))
);
CREATE INDEX IF NOT EXISTS trace_asset ON asset_movements(asset_id,created_at);
CREATE TABLE IF NOT EXISTS glove_history(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites, device_id INTEGER NOT NULL REFERENCES devices,
 created_at TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users, side TEXT NOT NULL,
 old_id INTEGER NOT NULL REFERENCES assets, new_id INTEGER NOT NULL REFERENCES assets,
 cable INTEGER NOT NULL, reason TEXT NOT NULL, destination TEXT NOT NULL, confirmed_by INTEGER REFERENCES users
);
CREATE TABLE IF NOT EXISTS inventory_checks(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites, actor INTEGER NOT NULL REFERENCES users,
 category TEXT NOT NULL, created_at TEXT NOT NULL, expected TEXT NOT NULL, scanned TEXT NOT NULL,
 closed_at TEXT, notes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS materials(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites,
 name TEXT NOT NULL, spec TEXT NOT NULL, unit TEXT NOT NULL,
 quantity INTEGER NOT NULL CHECK(quantity>=0), location TEXT NOT NULL,
 keeper TEXT NOT NULL, notes TEXT NOT NULL, revision INTEGER NOT NULL, updated TEXT NOT NULL,
 UNIQUE(site_id, name, spec, unit, location)
);
CREATE TABLE IF NOT EXISTS material_movements(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites,
 material_id INTEGER NOT NULL REFERENCES materials, actor INTEGER NOT NULL REFERENCES users,
 created_at TEXT NOT NULL, action TEXT NOT NULL, reason TEXT NOT NULL,
 change INTEGER NOT NULL, quantity INTEGER NOT NULL, snapshot TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS material_trace ON material_movements(site_id, material_id, id);
CREATE TABLE IF NOT EXISTS tasks(
 id INTEGER PRIMARY KEY,site_id INTEGER NOT NULL REFERENCES sites,name TEXT NOT NULL,
 category TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',instructions TEXT NOT NULL DEFAULT '',
 target INTEGER NOT NULL DEFAULT 1,target_hours REAL NOT NULL DEFAULT 0,
 recorded_count INTEGER NOT NULL DEFAULT 0,uploaded_count INTEGER NOT NULL DEFAULT 0,
 accepted INTEGER NOT NULL DEFAULT 0,rework INTEGER NOT NULL DEFAULT 0,
 priority INTEGER NOT NULL DEFAULT 1,deadline TEXT NOT NULL DEFAULT '',
 devices TEXT NOT NULL DEFAULT '',skill TEXT NOT NULL DEFAULT '',material TEXT NOT NULL DEFAULT '',
 difficulty REAL NOT NULL DEFAULT 1,scenario TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT '待分配',
 UNIQUE(site_id,name)
);
CREATE TABLE IF NOT EXISTS task_assignments(
 id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites,task_id INTEGER NOT NULL REFERENCES tasks,
 user_id INTEGER NOT NULL REFERENCES users, device_id INTEGER NOT NULL REFERENCES devices,
 actor INTEGER NOT NULL REFERENCES users,created_at TEXT NOT NULL, message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY,site_id INTEGER NOT NULL REFERENCES sites,device_id INTEGER NOT NULL REFERENCES devices,
 day TEXT NOT NULL, event_type TEXT NOT NULL,timestamp TEXT NOT NULL,session_id TEXT NOT NULL,
 component_id TEXT,error_code TEXT,metadata TEXT NOT NULL, task_id INTEGER REFERENCES tasks,
 user_id INTEGER REFERENCES users,event_id TEXT NOT NULL, UNIQUE(site_id,event_id)
);
CREATE INDEX IF NOT EXISTS event_dates ON events(site_id,day,device_id,timestamp);
CREATE INDEX IF NOT EXISTS heartbeat_dates ON events(site_id,device_id,event_type,timestamp);

