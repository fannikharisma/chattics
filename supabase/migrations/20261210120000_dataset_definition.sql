-- A Dataset stores the Question, the re-runnable Query template and the
-- Relative Period. The existing query_text stays as the last executed text.

alter table datasets
    add column if not exists question text,
    add column if not exists query_template text,
    add column if not exists period_days integer,
    add column if not exists source_message_id uuid
        references messages(id) on delete set null;

-- Older rows predate saving from a result. Backfill them so the new NOT NULL
-- columns apply without deleting data. New rows always get real values.
update datasets
set question = coalesce(question, name),
    query_template = coalesce(query_template, query_text),
    period_days = coalesce(period_days, 1)
where question is null
   or query_template is null
   or period_days is null;

alter table datasets
    alter column question set not null,
    alter column query_template set not null,
    alter column period_days set not null,
    add constraint datasets_period_days_check check (period_days > 0);