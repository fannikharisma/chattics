-- A Dataset re-runs its stored Query later, so the log keeps the template with
-- its two period placeholders and the number of days that was actually used.
alter table query_log
    add column if not exists query_template text,
    add column if not exists period_days integer
        check (period_days is null or period_days > 0);

-- A Question can fail before a Query exists (an unreadable AI reply, or a
-- Query the guard refuses). It still leaves a permanent row, so the Query
-- column may be empty. A row that ran always has one.
alter table query_log alter column query_text drop not null;