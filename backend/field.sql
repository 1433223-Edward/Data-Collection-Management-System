-- Explicit sign-in identity. A matching name or self-registered username never grants access.
CREATE TABLE IF NOT EXISTS field_links(
 site_id INTEGER REFERENCES sites, account TEXT NOT NULL, user_id INTEGER UNIQUE REFERENCES users,
 PRIMARY KEY(site_id,account)
);
-- Append-only daily overrides. NULL means resume following the linked workbook.
CREATE TABLE IF NOT EXISTS field_edits(
 id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER REFERENCES sites, account TEXT NOT NULL,
 day TEXT NOT NULL, segments TEXT, actor INTEGER REFERENCES users, stamp TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS field_day ON field_edits(site_id,account,day,id);
CREATE TABLE IF NOT EXISTS field_notes(
 site_id INTEGER NOT NULL REFERENCES sites, scene TEXT NOT NULL, account TEXT NOT NULL,
 name TEXT NOT NULL, body TEXT NOT NULL, revision INTEGER NOT NULL,
 actor INTEGER NOT NULL REFERENCES users, stamp TEXT NOT NULL,
 PRIMARY KEY(site_id,scene,account,name)
);
CREATE TABLE IF NOT EXISTS field_sources(
 id INTEGER PRIMARY KEY AUTOINCREMENT,site_id INTEGER REFERENCES sites,
 scene TEXT NOT NULL,digest TEXT NOT NULL,payload TEXT NOT NULL,
 actor INTEGER REFERENCES users,stamp TEXT NOT NULL, UNIQUE(site_id,scene,digest)
);
