create table if not exists applications(user_id integer primary key references users,contact text,school text,availability text,flex integer,period text,extra text,note text);
create table if not exists history(id integer primary key,site_id integer,user_id integer,actor integer,stamp text,status text,reason text);
create table if not exists referrals(user_id integer primary key references users,referrer integer references users,site_id integer,created text);
create table if not exists rewards(id integer primary key,site_id integer,user_id integer references users,newcomer integer references users,stage integer,day text,amount text,status text,unique(newcomer,stage,user_id));
create table if not exists courses(id integer primary key,site_id integer,position integer,title text,body text,media text,subtitle text,attachment text,public integer,version integer,active integer);
create table if not exists versions(id integer primary key,site_id integer,kind text,target integer,actor integer,stamp text,snapshot text);
create table if not exists progress(user_id integer references users,course_id integer references courses,version integer,seconds real,started text,finished text,primary key(user_id,course_id,version));
create table if not exists questions(id integer primary key,site_id integer,category text,type text,title text,options text,answer text,analysis text,critical integer,image text,active integer);
create table if not exists exams(id integer primary key,site_id integer,user_id integer references users,stamp text,paper text,answers text,score real,passed integer);
create table if not exists practical(id integer primary key,user_id integer references users,actor integer,stamp text,checks text,passed integer,note text);
create table if not exists feedback(id integer primary key,site_id integer,user_id integer,anonymous integer,category text,body text,attachment text,stamp text,status text,owner integer,result text);
create table if not exists replies(id integer primary key,ticket integer references feedback,actor integer,stamp text,status text,result text);
create index if not exists exam_user on exams(user_id,stamp);

