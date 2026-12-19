import json
import sqlite3

import pytest

from app.tools import ToolError


def order_ids(toolbox, **arguments) -> list[str]:
    result = toolbox.run("search_orders", json.dumps(arguments))
    return [record["order_id"] for record in result["records"]]


def test_search_orders_by_each_filter(toolbox):
    assert order_ids(toolbox, order_id="so-1003") == ["SO-1003"]
    assert order_ids(toolbox, customer="heron") == ["SO-1001", "SO-1004"]
    assert order_ids(toolbox, status="delayed") == ["SO-1003", "SO-1004", "SO-1007"]
    assert order_ids(toolbox, sku="UMB-300") == ["SO-1003", "SO-1007"]


def test_filters_combine_and_blanks_are_ignored(toolbox):
    found = order_ids(toolbox, customer="Driftwood", status="delayed", order_id="", sku=None)
    assert found == ["SO-1007"]


def test_order_includes_its_products(toolbox):
    record = toolbox.run("search_orders", '{"order_id": "SO-1007"}')["records"][0]
    assert record["delay_reason"] == "Waiting for stock"
    assert {(item["sku"], item["quantity"]) for item in record["items"]} == {
        ("UMB-300", 8),
        ("LAN-400", 25),
    }


def test_open_orders_list_the_warehouses_that_can_ship_them(toolbox):
    records = toolbox.run("search_orders", "{}")["records"]
    assert {r["order_id"]: r["can_ship_from"] for r in records if "can_ship_from" in r} == {
        "SO-1003": [],
        "SO-1004": ["EAST", "WEST"],
        "SO-1005": ["WEST"],
        "SO-1007": [],
        "SO-1008": ["WEST"],
    }


def test_inventory_subtracts_reserved_units(toolbox):
    result = toolbox.run("check_inventory", '{"sku": "CHR-100", "warehouse": "EAST"}')
    record = result["records"][0]
    assert (record["on_hand"], record["available"], record["low_stock"]) == (12, 0, True)


def test_low_stock_filter(toolbox):
    result = toolbox.run("check_inventory", '{"low_stock_only": true}')
    assert [(r["sku"], r["warehouse"]) for r in result["records"]] == [
        ("CHR-100", "EAST"),
        ("CUS-500", "EAST"),
        ("TBL-200", "WEST"),
        ("UMB-300", "EAST"),
        ("UMB-300", "WEST"),
    ]


def test_long_results_are_marked_as_truncated(toolbox, monkeypatch):
    monkeypatch.setattr("app.tools.MAX_RECORDS", 3)
    result = toolbox.run("search_orders", "{}")
    assert (result["total_matches"], result["truncated"], len(result["records"])) == (8, True, 3)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("delete_orders", "{}"),
        ("search_orders", '{"status": "lost"}'),
        ("search_orders", '{"sql": "DROP TABLE orders"}'),
        ("search_orders", "not json"),
    ],
)
def test_bad_requests_are_rejected(toolbox, name, arguments):
    with pytest.raises(ToolError):
        toolbox.run(name, arguments)


def test_sql_in_an_argument_is_only_text(toolbox):
    assert order_ids(toolbox, customer="' OR 1=1 --") == []
    assert len(order_ids(toolbox)) == 8


def test_database_connection_cannot_write(toolbox):
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        toolbox._select("DELETE FROM orders", {})


def test_definitions_use_plain_types(toolbox):
    definitions = {d["function"]["name"]: d["function"] for d in toolbox.definitions()}
    assert set(definitions) == {"search_orders", "check_inventory"}
    status = definitions["search_orders"]["parameters"]["properties"]["status"]
    assert status["type"] == "string" and "delayed" in status["enum"]
