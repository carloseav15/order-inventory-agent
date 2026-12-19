"""The two read-only tools the model may call.

The model never writes SQL. It picks a tool and fills in typed arguments; the queries below are
fixed, parameterized, and run on a connection that SQLite itself opens as read-only.
"""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

MAX_RECORDS = 20


class ToolError(Exception):
    """A problem the model can fix, such as a wrong argument. Its text is sent to the model."""


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def blank_means_missing(cls, value: Any) -> Any:
        """Models often send "" for filters they do not need."""
        if isinstance(value, str):
            value = value.strip()
        return None if value == "" else value


class SearchOrders(ToolArguments):
    """Search customer orders. Combine filters to narrow the results; omit those not needed.
    Returns status, dates, delay reason and the products in each order. For processing and
    delayed orders, 'can_ship_from' lists every warehouse that alone has enough available
    stock for the whole order; an empty list means no single warehouse does."""

    order_id: str | None = Field(None, description="Exact order ID, for example SO-1001")
    customer: str | None = Field(None, description="Full or partial customer name")
    status: Literal["processing", "shipped", "delivered", "delayed", "cancelled"] | None = Field(
        None, description="Order status"
    )
    sku: str | None = Field(None, description="Only orders with this product SKU")


class CheckInventory(ToolArguments):
    """Check stock by product and warehouse. Omit all filters to list everything.
    'available' is on_hand minus reserved. 'low_stock' means available is at or below the
    reorder point."""

    sku: str | None = Field(None, description="Exact product SKU, for example CHR-100")
    product_name: str | None = Field(None, description="Full or partial product name, in English")
    warehouse: Literal["EAST", "WEST"] | None = Field(None, description="Warehouse code")
    low_stock_only: bool | None = Field(None, description="True to list only low-stock items")


ORDERS_QUERY = """
SELECT o.order_id, o.customer, o.status, o.ordered_on, o.promised_on, o.delay_reason,
       (SELECT json_group_array(json_object(
                   'sku', l.sku, 'product', p.name, 'quantity', l.quantity))
          FROM order_lines l JOIN products p USING (sku)
         WHERE l.order_id = o.order_id) AS items,
       (SELECT json_group_array(w.warehouse)
          FROM (SELECT DISTINCT warehouse FROM inventory ORDER BY warehouse) w
         WHERE NOT EXISTS (
                   SELECT 1 FROM order_lines l
                     LEFT JOIN inventory i ON i.sku = l.sku AND i.warehouse = w.warehouse
                    WHERE l.order_id = o.order_id
                      AND coalesce(i.on_hand - i.reserved, 0) < l.quantity)) AS can_ship_from
  FROM orders o
 WHERE (:order_id IS NULL OR o.order_id = upper(:order_id))
   AND (:customer IS NULL OR instr(lower(o.customer), lower(:customer)) > 0)
   AND (:status IS NULL OR o.status = :status)
   AND (:sku IS NULL OR EXISTS (
           SELECT 1 FROM order_lines l WHERE l.order_id = o.order_id AND l.sku = upper(:sku)))
 ORDER BY o.order_id
"""

INVENTORY_QUERY = """
SELECT i.sku, p.name AS product, i.warehouse, i.on_hand, i.reserved,
       i.on_hand - i.reserved AS available, i.reorder_point,
       i.on_hand - i.reserved <= i.reorder_point AS low_stock
  FROM inventory i JOIN products p USING (sku)
 WHERE (:sku IS NULL OR i.sku = upper(:sku))
   AND (:product_name IS NULL OR instr(lower(p.name), lower(:product_name)) > 0)
   AND (:warehouse IS NULL OR i.warehouse = :warehouse)
   AND (:low_stock_only IS NOT 1 OR i.on_hand - i.reserved <= i.reorder_point)
 ORDER BY i.sku, i.warehouse
"""


class Toolbox:
    """Describes the tools to the model and runs the ones it asks for."""

    def __init__(self, database_path: Path) -> None:
        self._database_path = database_path
        self._tools: dict[str, tuple[type[ToolArguments], Callable[[dict], list[dict]]]] = {
            "search_orders": (SearchOrders, self._search_orders),
            "check_inventory": (CheckInventory, self._check_inventory),
        }

    def definitions(self) -> list[dict]:
        """Tool descriptions in the JSON format the watsonx chat API expects."""
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": " ".join((arguments.__doc__ or "").split()),
                    "parameters": _simple_schema(arguments),
                },
            }
            for name, (arguments, _) in self._tools.items()
        ]

    def run(self, name: str, raw_arguments: str) -> dict:
        """Validate the model's arguments, run the query and return the matching records."""
        if name not in self._tools:
            raise ToolError(f"Unknown tool '{name}'. Available tools: {', '.join(self._tools)}.")
        arguments_type, query = self._tools[name]
        try:
            arguments = arguments_type.model_validate_json(raw_arguments or "{}")
        except ValidationError as error:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in error.errors()
            )
            raise ToolError(f"Invalid arguments for {name}. {problems}") from error
        records = query(arguments.model_dump())
        return {
            "total_matches": len(records),
            "truncated": len(records) > MAX_RECORDS,
            "records": records[:MAX_RECORDS],
        }

    def _search_orders(self, arguments: dict) -> list[dict]:
        records = self._select(ORDERS_QUERY, arguments)
        for record in records:
            record["items"] = json.loads(record["items"])
            warehouses = json.loads(record.pop("can_ship_from"))
            if record["status"] in ("processing", "delayed"):
                record["can_ship_from"] = warehouses
        return records

    def _check_inventory(self, arguments: dict) -> list[dict]:
        records = self._select(INVENTORY_QUERY, arguments)
        return [{**record, "low_stock": bool(record["low_stock"])} for record in records]

    def _select(self, sql: str, arguments: dict) -> list[dict]:
        uri = f"{self._database_path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(sql, arguments)]


def _simple_schema(arguments: type[ToolArguments]) -> dict:
    """Reduce Pydantic's schema to plain types, which smaller models follow more reliably."""
    properties = {}
    for name, field in arguments.model_json_schema()["properties"].items():
        value_type = next(option for option in field["anyOf"] if option["type"] != "null")
        properties[name] = {**value_type, "description": field["description"]}
    return {"type": "object", "properties": properties, "required": []}
