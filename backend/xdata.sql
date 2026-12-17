create table if not exists xdata_batches(
 id integer primary key,site_id integer not null references sites,source text not null,scene text not null,
 actor integer not null references users,created text not null,start text not null,end text not null,basis text not null,
 cutoff text, status text not null,error text,digest text, snapshot text, previous integer references xdata_batches,
 reviewer integer references users, reviewed text, import_id integer references import_batches, mapping text);
create index if not exists xdata_scope on xdata_batches(site_id,source,scene,start,end,basis,id);
create table if not exists xdata_pages(
 batch_id integer references xdata_batches, seq integer, path text, params text, digest text, payload blob,
 primary key(batch_id,seq));
create table if not exists xdata_links(
 id integer primary key,site_id integer references sites,source text,scene text,kind text,external text,
 local_id integer,start text,end text,actor integer references users,created text,revoked text);
create index if not exists xdata_lookup on xdata_links(site_id,source,scene,kind,external,start,end);
