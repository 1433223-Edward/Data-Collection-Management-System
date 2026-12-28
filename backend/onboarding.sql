-- Opt-in at the site level. Keep employee courses, scores and permissions intact.
create table if not exists onboarding_members(
    user_id integer primary key references users,
    visited text,
    joined text,
    joined_by integer references users
);

-- The training round changes only when the owner explicitly orders retraining.
-- Both the issued questions and the grading policy are immutable snapshots.
create table if not exists onboarding_exams(
    id integer primary key,
    user_id integer not null references onboarding_members,
    round integer not null,
    version text not null,
    confirmed text not null,
    threshold integer not null,
    critical_required integer not null,
    paper text not null,
    answers text,
    stamp text,
    score real,
    passed integer
);
create index if not exists onboarding_history on onboarding_exams(user_id, id desc);
create unique index if not exists onboarding_open on onboarding_exams(user_id, round) where stamp is null;

-- Site-scoped settings hold only the active lesson. Keep a snapshot of the
-- associated reading and chapter cues with each replaced, immutable video.
create table if not exists lesson_versions(
    site_id integer not null references sites,
    resource_id text not null,
    snapshot text not null,
    archived_at text not null,
    primary key(site_id, resource_id)
) without rowid;

-- The primary key also supports a single query for an entire current roster.
-- Completion of a video does not confer an exam pass or a staff qualification.
create table if not exists lesson_progress(
    site_id integer not null references sites,
    version text not null,
    round integer not null,
    resource_id text not null,
    user_id integer not null references onboarding_members,
    duration real not null check(duration > 0),
    position real not null check(position between 0 and duration),
    intervals text not null,
    coverage real not null check(coverage between 0 and 100),
    last_watched_at text,
    completed_at text,
    read_at text,
    primary key(site_id, version, round, resource_id, user_id)
) without rowid;
