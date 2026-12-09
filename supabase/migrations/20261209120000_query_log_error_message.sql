-- The Query Log detail must show why a Question failed. Store the plain message
-- the API already showed the User: never SQL, a traceback or driver text.
alter table query_log
    add column if not exists error_message text;