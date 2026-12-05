-- An Assumption's Yes/No belongs to the Query Log row that produced it.
-- Pulled forward from ticket 10: without this link the verdict would have to
-- guess which row to update when the same Question is asked twice.
alter table messages
    add column if not exists query_log_id uuid
        references query_log(id) on delete set null;

create index if not exists messages_query_log_id_idx
    on messages (query_log_id);