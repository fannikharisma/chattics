"""Dashboards ticket 16: private tabs, items, layout suggestion and deletion."""

from sqlalchemy import text

from app.ai import LayoutSuggestion, LayoutSuggestionItem
from tests.conftest import auth, make_user, seed_pipeline, signin_as

_LATE = "which vendors delivered late?"
_CONFIGS = {
    "bar": {"type": "bar", "x": "vendor_id", "y": "po_units"},
    "line": {"type": "line", "x": "month", "y": "po_units"},
    "pie": {"type": "pie", "slices": "vendor_id", "slice_size": "po_units"},
    "single_number": {"type": "single_number", "number_mode": "first"},
}


def _seeded(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    asked = client.post(
        f"/api/conversations/{seeded.conversation.id}/messages",
        json={"question": _LATE},
        headers=auth(token),
    )
    assert asked.status_code == 200, asked.text
    saved = client.post(
        "/api/datasets",
        json={"message_id": asked.json()["message_id"], "name": "Late deliveries"},
        headers=auth(token),
    )
    assert saved.status_code == 201, saved.text
    return seeded, token, saved.json()


def _chart(client, token, dataset_id, name, kind="bar"):
    response = client.post(
        "/api/charts",
        json={"dataset_id": dataset_id, "name": name, "config": _CONFIGS[kind]},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _dashboard(client, token, name="Weekly review"):
    response = client.post(
        "/api/dashboards", json={"name": name}, headers=auth(token)
    )
    assert response.status_code == 201, response.text
    return response.json()


def _item(client, token, dashboard_id, chart_id):
    response = client.post(
        f"/api/dashboards/{dashboard_id}/items",
        json={"chart_id": chart_id},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _add(client, token, dashboard_id, chart_id, name, kind="bar", dataset=None):
    chart = _chart(client, token, dataset, name, kind)
    return _item(client, token, dashboard_id, chart["id"])


def _suggest(client, token, dashboard_id):
    response = client.post(
        f"/api/dashboards/{dashboard_id}/suggest-layout", headers=auth(token)
    )
    assert response.status_code == 200, response.text
    return response.json()


def _items(client, token, dashboard_id):
    response = client.get(f"/api/dashboards/{dashboard_id}", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_create_and_list_dashboard(client, db, settings):
    _, token, _ = _seeded(client, db, settings)

    created = _dashboard(client, token)

    assert created["name"] == "Weekly review"
    assert created["chart_count"] == 0
    assert created["updated_at"]
    listed = client.get("/api/dashboards", headers=auth(token))
    assert listed.status_code == 200, listed.text
    assert [row["name"] for row in listed.json()] == ["Weekly review"]


def test_dashboard_name_is_required_and_unique_per_user(client, db, settings):
    seeded, token, _ = _seeded(client, db, settings)
    blank = client.post(
        "/api/dashboards", json={"name": "  "}, headers=auth(token)
    )
    assert blank.status_code == 400
    assert blank.json()["error"]["fields"]["name"]
    assert _dashboard(client, token)
    duplicate = client.post(
        "/api/dashboards", json={"name": "WEEKLY REVIEW"}, headers=auth(token)
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "dashboard_name_taken"

    colleague = make_user(
        db, seeded.tenant.id, "user", "colleague@northwind.test"
    )
    colleague_token = signin_as(db, client, colleague)
    allowed = client.post(
        "/api/dashboards",
        json={"name": "Weekly review"},
        headers=auth(colleague_token),
    )
    assert allowed.status_code == 201, allowed.text


def test_rename_updates_the_list(client, db, settings):
    _, token, _ = _seeded(client, db, settings)
    created = _dashboard(client, token)

    response = client.patch(
        f"/api/dashboards/{created['id']}",
        json={"name": "Finance review"},
        headers=auth(token),
    )

    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Finance review"
    assert response.json()["updated_at"] > created["updated_at"]
    listed = client.get("/api/dashboards", headers=auth(token)).json()
    assert listed[0]["name"] == "Finance review"


def test_delete_dashboard_keeps_its_charts(client, db, settings):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    first = _add(client, token, created["id"], None, "First", "bar", dataset["id"])
    second = _add(
        client, token, created["id"], None, "Second", "single_number", dataset["id"]
    )

    response = client.delete(
        f"/api/dashboards/{created['id']}", headers=auth(token)
    )

    assert response.status_code == 204
    assert client.get(
        f"/api/dashboards/{created['id']}", headers=auth(token)
    ).status_code == 404
    assert (
        db.execute(
            text("select count(*) from dashboard_items where dashboard_id = :id"),
            {"id": created["id"]},
        ).scalar_one()
        == 0
    )
    gallery = client.get("/api/charts", headers=auth(token)).json()
    assert {row["id"] for row in gallery} == {first["chart_id"], second["chart_id"]}


def test_add_chart_uses_default_widths(client, db, settings):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)

    single = _add(
        client, token, created["id"], None, "Number", "single_number", dataset["id"]
    )
    bar = _add(client, token, created["id"], None, "Bars", "bar", dataset["id"])

    assert single["width"] == "quarter"
    assert bar["width"] == "half"


def test_add_is_not_duplicated(client, db, settings):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    chart = _chart(client, token, dataset["id"], "Bars", "bar")
    _item(client, token, created["id"], chart["id"])

    again = client.post(
        f"/api/dashboards/{created['id']}/items",
        json={"chart_id": chart["id"]},
        headers=auth(token),
    )

    assert again.status_code == 409
    assert again.json()["error"]["code"] == "chart_already_on_dashboard"
    assert len(_items(client, token, created["id"])) == 1


def test_cannot_add_someone_elses_chart(client, db, settings):
    seeded, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    colleague = make_user(
        db, seeded.tenant.id, "user", "colleague@northwind.test"
    )
    colleague_token = signin_as(db, client, colleague)
    conversation = client.post(
        "/api/conversations", headers=auth(colleague_token)
    )
    asked = client.post(
        f"/api/conversations/{conversation.json()['id']}/messages",
        json={"question": _LATE},
        headers=auth(colleague_token),
    )
    theirs = client.post(
        "/api/datasets",
        json={"message_id": asked.json()["message_id"], "name": "Theirs"},
        headers=auth(colleague_token),
    ).json()
    their_chart = _chart(
        client, colleague_token, theirs["id"], "Theirs", "bar"
    )

    response = client.post(
        f"/api/dashboards/{created['id']}/items",
        json={"chart_id": their_chart["id"]},
        headers=auth(token),
    )

    assert response.status_code == 404
    assert _items(client, token, created["id"]) == []


def test_reorder_and_resize(client, db, settings):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    first = _add(client, token, created["id"], None, "First", "bar", dataset["id"])
    second = _add(client, token, created["id"], None, "Second", "bar", dataset["id"])
    third = _add(client, token, created["id"], None, "Third", "bar", dataset["id"])

    moved = client.patch(
        f"/api/dashboards/{created['id']}/items/{third['item_id']}",
        json={"position": 0},
        headers=auth(token),
    )
    assert moved.status_code == 200, moved.text
    resized = client.patch(
        f"/api/dashboards/{created['id']}/items/{first['item_id']}",
        json={"width": "full"},
        headers=auth(token),
    )
    assert resized.status_code == 200, resized.text
    assert resized.json()["width"] == "full"

    items = _items(client, token, created["id"])
    assert [row["chart_name"] for row in items] == ["Third", "First", "Second"]
    assert [row["position"] for row in items] == [0, 1, 2]
    assert len({row["position"] for row in items}) == 3


def test_remove_item_keeps_the_chart(client, db, settings):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    item = _add(client, token, created["id"], None, "Bars", "bar", dataset["id"])

    response = client.delete(
        f"/api/dashboards/{created['id']}/items/{item['item_id']}",
        headers=auth(token),
    )

    assert response.status_code == 204
    assert _items(client, token, created["id"]) == []
    gallery = client.get("/api/charts", headers=auth(token)).json()
    assert [row["id"] for row in gallery] == [item["chart_id"]]
    readded = client.post(
        f"/api/dashboards/{created['id']}/items",
        json={"chart_id": item["chart_id"]},
        headers=auth(token),
    )
    assert readded.status_code == 201, readded.text


def test_each_mutation_bumps_updated_at(client, db, settings):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    stamps = [created["updated_at"]]
    item = _item(
        client,
        token,
        created["id"],
        _chart(client, token, dataset["id"], "Bars", "bar")["id"],
    )
    stamps.append(
        client.get(
            f"/api/dashboards/{created['id']}", headers=auth(token)
        ).json()["updated_at"]
    )
    client.patch(
        f"/api/dashboards/{created['id']}/items/{item['item_id']}",
        json={"position": 0},
        headers=auth(token),
    )
    stamps.append(
        client.get(
            f"/api/dashboards/{created['id']}", headers=auth(token)
        ).json()["updated_at"]
    )
    client.patch(
        f"/api/dashboards/{created['id']}/items/{item['item_id']}",
        json={"width": "full"},
        headers=auth(token),
    )
    stamps.append(
        client.get(
            f"/api/dashboards/{created['id']}", headers=auth(token)
        ).json()["updated_at"]
    )
    client.delete(
        f"/api/dashboards/{created['id']}/items/{item['item_id']}",
        headers=auth(token),
    )
    stamps.append(
        client.get(
            f"/api/dashboards/{created['id']}", headers=auth(token)
        ).json()["updated_at"]
    )

    assert stamps == sorted(set(stamps))


def test_fallback_rules_for_single_numbers(client, db, settings, fake_ai):
    _, token, dataset = _seeded(client, db, settings)
    fake_ai.layout_failure = True
    expected = {4: "quarter", 3: "third", 2: "half", 1: "third"}

    for count, width in expected.items():
        created = _dashboard(client, token, f"Numbers {count}")
        for index in range(count):
            _add(
                client,
                token,
                created["id"],
                None,
                f"Number {count}-{index}",
                "single_number",
                dataset["id"],
            )
        body = _suggest(client, token, created["id"])
        assert body["fallback_used"] is True
        assert [row["width"] for row in body["items"]] == [width] * count
        assert [row["position"] for row in body["items"]] == list(range(count))


def test_fallback_orders_lines_then_bars_and_pies(
    client, db, settings, fake_ai
):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    _add(client, token, created["id"], None, "Bar one", "bar", dataset["id"])
    _add(client, token, created["id"], None, "Trend", "line", dataset["id"])
    _add(
        client, token, created["id"], None, "Number", "single_number", dataset["id"]
    )
    _add(client, token, created["id"], None, "Slice", "pie", dataset["id"])
    _add(client, token, created["id"], None, "Bar two", "bar", dataset["id"])
    fake_ai.layout_failure = True

    body = _suggest(client, token, created["id"])

    assert body["fallback_used"] is True
    items = _items(client, token, created["id"])
    by_id = {row["item_id"]: row for row in items}
    ordered = [by_id[row["item_id"]]["chart_name"] for row in body["items"]]
    assert ordered == ["Number", "Trend", "Bar one", "Slice", "Bar two"]
    assert [row["width"] for row in body["items"]] == [
        "third",
        "full",
        "half",
        "half",
        "full",
    ]


def test_ai_suggestion_is_returned_when_valid(client, db, settings, fake_ai):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    _add(client, token, created["id"], None, "Bars", "bar", dataset["id"])
    _add(
        client, token, created["id"], None, "Number", "single_number", dataset["id"]
    )
    fake_ai.layout_response = LayoutSuggestion(
        explanation="Keep the number visible, then the trend.",
        items=[
            LayoutSuggestionItem(title="Number", width="half"),
            LayoutSuggestionItem(title="Bars", width="full"),
        ],
    )

    body = _suggest(client, token, created["id"])

    assert body["fallback_used"] is False
    assert body["explanation"] == "Keep the number visible, then the trend."
    items = _items(client, token, created["id"])
    by_id = {row["item_id"]: row for row in items}
    assert [by_id[row["item_id"]]["chart_name"] for row in body["items"]] == [
        "Number",
        "Bars",
    ]
    assert [row["width"] for row in body["items"]] == ["half", "full"]


def test_malformed_ai_suggestion_falls_back(client, db, settings, fake_ai):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    _add(client, token, created["id"], None, "Bars", "bar", dataset["id"])
    _add(client, token, created["id"], None, "Pie", "pie", dataset["id"])
    fake_ai.layout_response = LayoutSuggestion(
        explanation="Incomplete.",
        items=[LayoutSuggestionItem(title="Bars", width="half")],
    )

    body = _suggest(client, token, created["id"])

    assert body["fallback_used"] is True
    assert len(body["items"]) == 2
    assert [row["width"] for row in body["items"]] == ["half", "half"]


def test_suggestion_does_not_change_the_dashboard(client, db, settings, fake_ai):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    _add(client, token, created["id"], None, "Bars", "bar", dataset["id"])
    _add(client, token, created["id"], None, "Pie", "pie", dataset["id"])
    before = [
        (row["item_id"], row["position"], row["width"])
        for row in _items(client, token, created["id"])
    ]

    _suggest(client, token, created["id"])

    after = [
        (row["item_id"], row["position"], row["width"])
        for row in _items(client, token, created["id"])
    ]
    assert after == before


def test_suggestion_input_contains_no_rows(client, db, settings, fake_ai):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    _add(
        client, token, created["id"], None, "Number", "single_number", dataset["id"]
    )

    _suggest(client, token, created["id"])

    briefing = fake_ai.layout_calls[-1]
    assert set(briefing) == {"dashboard", "charts"}
    assert set(briefing["charts"][0]) == {"title", "type", "period_days"}
    assert briefing["charts"][0]["title"] == "Number"
    assert "Northwind Traders" not in str(briefing)


def test_opening_the_dashboard_does_not_call_the_ai(
    client, db, settings, fake_ai
):
    seeded, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    item = _add(client, token, created["id"], None, "Bars", "bar", dataset["id"])
    layouts = len(fake_ai.layout_calls)
    answers = len(fake_ai.answer_calls)
    logs = db.execute(
        text("select count(*) from query_log where tenant_id = :tenant"),
        {"tenant": seeded.tenant.id},
    ).scalar_one()

    assert client.get(
        f"/api/dashboards/{created['id']}", headers=auth(token)
    ).status_code == 200
    assert client.get(
        f"/api/charts/{item['chart_id']}/data", headers=auth(token)
    ).status_code == 200

    assert len(fake_ai.layout_calls) == layouts
    assert len(fake_ai.answer_calls) == answers
    assert (
        db.execute(
            text("select count(*) from query_log where tenant_id = :tenant"),
            {"tenant": seeded.tenant.id},
        ).scalar_one()
        == logs
    )


def test_deleting_a_chart_removes_its_items(client, db, settings):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    first = _add(client, token, created["id"], None, "First", "bar", dataset["id"])
    second = _add(client, token, created["id"], None, "Second", "bar", dataset["id"])

    response = client.delete(
        f"/api/charts/{first['chart_id']}", headers=auth(token)
    )

    assert response.status_code == 200, response.text
    items = _items(client, token, created["id"])
    assert [row["chart_id"] for row in items] == [second["chart_id"]]
    assert [row["position"] for row in items] == [0]


def test_dashboard_privacy(client, db, settings):
    seeded, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    item = _add(client, token, created["id"], None, "Bars", "bar", dataset["id"])
    colleague = make_user(
        db, seeded.tenant.id, "user", "colleague@northwind.test"
    )
    other = signin_as(db, client, colleague)

    assert client.get(
        f"/api/dashboards/{created['id']}", headers=auth(other)
    ).status_code == 404
    assert client.patch(
        f"/api/dashboards/{created['id']}",
        json={"name": "Theirs"},
        headers=auth(other),
    ).status_code == 404
    assert client.delete(
        f"/api/dashboards/{created['id']}", headers=auth(other)
    ).status_code == 404
    assert client.post(
        f"/api/dashboards/{created['id']}/items",
        json={"chart_id": item["chart_id"]},
        headers=auth(other),
    ).status_code == 404
    assert client.patch(
        f"/api/dashboards/{created['id']}/items/{item['item_id']}",
        json={"width": "full"},
        headers=auth(other),
    ).status_code == 404
    assert client.delete(
        f"/api/dashboards/{created['id']}/items/{item['item_id']}",
        headers=auth(other),
    ).status_code == 404
    assert client.post(
        f"/api/dashboards/{created['id']}/suggest-layout", headers=auth(other)
    ).status_code == 404


def test_dashboard_is_invisible_to_another_tenant(client, db, settings):
    _, token, dataset = _seeded(client, db, settings)
    created = _dashboard(client, token)
    item = _add(client, token, created["id"], None, "Bars", "bar", dataset["id"])
    other = seed_pipeline(db, settings, name="Contoso Foods")
    other_token = signin_as(db, client, other.user.id)

    listed = client.get("/api/dashboards", headers=auth(other_token))
    assert listed.status_code == 200
    assert listed.json() == []
    assert client.get(
        f"/api/dashboards/{created['id']}", headers=auth(other_token)
    ).status_code == 404
    assert client.patch(
        f"/api/dashboards/{created['id']}",
        json={"name": "Stolen"},
        headers=auth(other_token),
    ).status_code == 404
    assert client.delete(
        f"/api/dashboards/{created['id']}", headers=auth(other_token)
    ).status_code == 404
    assert client.post(
        f"/api/dashboards/{created['id']}/items",
        json={"chart_id": item["chart_id"]},
        headers=auth(other_token),
    ).status_code == 404
    assert client.patch(
        f"/api/dashboards/{created['id']}/items/{item['item_id']}",
        json={"width": "full"},
        headers=auth(other_token),
    ).status_code == 404
    assert client.post(
        f"/api/dashboards/{created['id']}/suggest-layout",
        headers=auth(other_token),
    ).status_code == 404
    assert client.get(
        f"/api/dashboards/{created['id']}", headers=auth(token)
    ).status_code == 200
