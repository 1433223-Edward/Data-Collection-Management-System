CREATE TABLE IF NOT EXISTS plan_days(
 site_id INTEGER REFERENCES sites, day TEXT, start INTEGER NOT NULL, end INTEGER NOT NULL, 
 templates TEXT NOT NULL, deadline INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(site_id,day)
);
CREATE TABLE IF NOT EXISTS availability(
 id INTEGER PRIMARY KEY, site_id INTEGER REFERENCES sites,user_id INTEGER REFERENCES users,
 day TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, 
 temporary INTEGER DEFAULT 0, preferred INTEGER DEFAULT 0, double_ok INTEGER DEFAULT 0,
 UNIQUE(site_id,day,user_id,start,end), CHECK(0<=start AND start<end AND end<=1440)
);
CREATE TABLE IF NOT EXISTS shifts(
 id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER REFERENCES sites,user_id INTEGER REFERENCES users,
 day TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, device_id INTEGER REFERENCES devices,
 task_id INTEGER REFERENCES tasks, kind TEXT NOT NULL, status TEXT NOT NULL DEFAULT '草稿',
 scarce INTEGER NOT NULL DEFAULT 0, locked INTEGER NOT NULL DEFAULT 0, 
 material TEXT NOT NULL DEFAULT '', double_ok INTEGER DEFAULT 0, confirmed TEXT,
 CHECK(0<=start AND start<end AND end<=1440)
);
CREATE INDEX IF NOT EXISTS roster ON shifts(site_id,day,device_id,start,end);
CREATE TABLE IF NOT EXISTS attendance(
 id INTEGER PRIMARY KEY,site_id INTEGER REFERENCES sites,user_id INTEGER REFERENCES users,
 day TEXT NOT NULL,start INTEGER NOT NULL,end INTEGER NOT NULL,shift_id INTEGER UNIQUE REFERENCES shifts,
 actor INTEGER REFERENCES users,stamp TEXT, CHECK(0<=start AND start<end AND end<=1440)
);
CREATE INDEX IF NOT EXISTS present ON attendance(site_id,day,user_id);
CREATE TABLE IF NOT EXISTS plan_requests(
 id INTEGER PRIMARY KEY,site_id INTEGER REFERENCES sites,user_id INTEGER REFERENCES users,
 shift_id INTEGER REFERENCES shifts,day TEXT NOT NULL,kind TEXT NOT NULL,reason TEXT NOT NULL,
 status TEXT DEFAULT '待处理',stamp TEXT NOT NULL,response TEXT,actor INTEGER REFERENCES users
);
CREATE UNIQUE INDEX IF NOT EXISTS pending_plan ON plan_requests(site_id,day,user_id,kind,coalesce(shift_id,0)) WHERE status='待处理';
CREATE TABLE IF NOT EXISTS plan_offers(
 request_id INTEGER PRIMARY KEY REFERENCES plan_requests,
 start INTEGER NOT NULL,end INTEGER NOT NULL,CHECK(start>=0 AND start<end AND end<=1440)
);
CREATE TABLE IF NOT EXISTS plan_runs(
 id INTEGER PRIMARY KEY,site_id INTEGER REFERENCES sites, day TEXT, mode TEXT, stamp TEXT,
 minutes INTEGER, strict REAL, cost REAL, whole INTEGER, proof TEXT, snapshot TEXT
);
