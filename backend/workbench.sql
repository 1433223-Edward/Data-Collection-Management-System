CREATE TABLE IF NOT EXISTS task_labels(
 site_id INTEGER NOT NULL REFERENCES sites,scene TEXT NOT NULL,family TEXT NOT NULL,
 title TEXT NOT NULL, scenario TEXT NOT NULL,tags TEXT NOT NULL,PRIMARY KEY(site_id,scene,family)
);
CREATE TABLE IF NOT EXISTS task_dispatch(
 id INTEGER PRIMARY KEY AUTOINCREMENT,site_id INTEGER NOT NULL REFERENCES sites,
 scene TEXT NOT NULL, task_id TEXT NOT NULL,task_name TEXT NOT NULL,
 account TEXT NOT NULL,person TEXT NOT NULL, day TEXT NOT NULL, shift TEXT NOT NULL,
 note TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users, stamp TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT '已分配'
);
CREATE INDEX IF NOT EXISTS dispatch_by_account ON task_dispatch(site_id,scene,account,state);
