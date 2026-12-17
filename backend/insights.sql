create table if not exists documents(id integer primary key,site_id integer references sites,category text,title text,body text,link text,attachment text,course integer,public integer,stamp text,actor integer,visibility text);
create table if not exists reports(id integer primary key,site_id integer references sites,kind text,start text,end text,title text,body text,snapshot text,stamp text,actor integer,link text,unique(site_id,kind,end));

