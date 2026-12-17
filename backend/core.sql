pragma user_version=1;
create table if not exists projects(id integer primary key,name text not null);
create table if not exists sites(id integer primary key,project_id integer references projects,name text not null);
create table if not exists settings(site_id integer references sites,key text,value text,primary key(site_id,key));
create table if not exists users(
 id integer primary key,site_id integer references sites,username text collate nocase unique not null,name text not null,
 password text not null, role text not null,status text not null,qualified integer default 0,skills text default '',
 code text unique,mentor integer references users,created text not null,major text default '',grade text default '');
create table if not exists sessions(token text primary key,user_id integer references users,expires integer);
create table if not exists attempts(ip text,stamp integer);
create table if not exists audit(id integer primary key,site_id integer,user_id integer,stamp text,action text,object text);
create table if not exists notifications(id integer primary key,site_id integer,user_id integer references users,stamp text,text text,seen integer default 0);
create table if not exists files(id text primary key,site_id integer,user_id integer,scope text,name text,content blob);
create index if not exists idx_audit on audit(site_id,stamp);
create index if not exists idx_notify on notifications(site_id,user_id);

