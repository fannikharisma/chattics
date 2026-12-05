"""Query validation — pure checks. No HTTP, no database, no connector."""

import pytest

from app.errors import AppError
from app.query_guard import guard_query

_ALLOWED = {"dim_vendor", "fact_monthly_po", "fact_monthly_forecast"}
_PROJECT = "northwind-analytics"
_DATASET = "procurement_dw"


def guard(query: str, **overrides) -> tuple[str, dict[str, str]]:
    arguments = {
        "dialect": "bigquery",
        "allowed_tables": _ALLOWED,
        "period_days": 30,
        "project": _PROJECT,
        "dataset": _DATASET,
    }
    return guard_query(query, **{**arguments, **overrides})


def test_plain_query_gets_the_row_cap():
    sql, checks = guard("select * from dim_vendor")

    assert sql == "SELECT * FROM dim_vendor LIMIT 10000"
    assert checks["row_limit"] == "At most 10,000 rows are returned."


def test_bigger_existing_limit_is_lowered_to_the_cap():
    sql, _ = guard("select * from dim_vendor limit 999999")

    assert sql == "SELECT * FROM dim_vendor LIMIT 10000"


def test_smaller_existing_limit_is_kept():
    sql, checks = guard("select * from dim_vendor limit 5")

    assert sql == "SELECT * FROM dim_vendor LIMIT 5"
    assert checks["row_limit"] == "At most 5 rows are returned."


def test_checks_carry_the_four_sentences():
    _, checks = guard("select * from dim_vendor")

    assert set(checks) == {
        "read_only",
        "allowed_tables",
        "maximum_period",
        "row_limit",
    }
    assert all(sentence for sentence in checks.values())
    assert "30 days" in checks["maximum_period"]


def test_two_statements_are_rejected():
    with pytest.raises(AppError) as raised:
        guard("select 1; select 2")

    assert raised.value.code == "query_multiple_statements"
    assert raised.value.status == 422


@pytest.mark.parametrize(
    "query",
    [
        "delete from fact_monthly_po",
        "update dim_vendor set country = 'X'",
        "insert into dim_vendor select 1",
        "create table stolen as select * from dim_vendor",
        "select * into other from dim_vendor",
        "show tables",
    ],
)
def test_anything_but_a_read_is_rejected(query):
    with pytest.raises(AppError) as raised:
        guard(query)

    assert raised.value.code == "query_not_read_only"


def test_unknown_table_is_named():
    with pytest.raises(AppError) as raised:
        guard("select * from payroll_secrets")

    assert raised.value.code == "table_not_allowed"
    assert "payroll_secrets" in raised.value.message


def test_cte_alias_is_not_mistaken_for_a_table():
    sql, _ = guard(
        "with recent as (select * from fact_monthly_po) select * from recent"
    )

    assert sql == (
        "WITH recent AS (SELECT * FROM fact_monthly_po) "
        "SELECT * FROM recent LIMIT 10000"
    )


def test_table_qualified_with_its_own_dataset_is_allowed():
    sql, _ = guard("select * from procurement_dw.fact_monthly_po")

    assert sql == "SELECT * FROM procurement_dw.fact_monthly_po LIMIT 10000"


def test_table_qualified_with_another_dataset_is_rejected():
    with pytest.raises(AppError) as raised:
        guard("select * from payroll.fact_monthly_po")

    assert raised.value.code == "table_not_allowed"


def test_table_qualified_with_another_project_is_rejected():
    with pytest.raises(AppError) as raised:
        guard("select * from other-project.procurement_dw.fact_monthly_po")

    assert raised.value.code == "table_not_allowed"


def test_unreadable_sql_is_a_plain_failure():
    with pytest.raises(AppError) as raised:
        guard("select from where")

    assert raised.value.code == "query_invalid"
    assert raised.value.status == 422