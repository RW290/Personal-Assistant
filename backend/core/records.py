"""Lists and records (quotes, gift ideas, travel wishes, addresses) and the money-owed ledger.
In Postgres when DATABASE_URL is set, else in memory. Money is kept in whole cents, and totals are added up by code, never by the model."""
from __future__ import annotations

import datetime as dt
import secrets
import threading

from backend.core import db
from backend.core.config import DATABASE_URL

KINDS = ("quote", "gift_idea", "travel", "address", "page")
MAX_ITEMS = 1000
MAX_DEBTS = 1000


def new_id() -> str:
    return secrets.token_hex(4)


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def net_by_person(debts: list[dict]) -> dict[str, int]:
    """Cents each person and I are apart, from open debts only: above 0 they owe me, below 0 I owe them."""
    totals = {}
    for debt in debts:
        if debt["settled"]:
            continue
        sign = 1 if debt["direction"] == "they_owe" else -1
        totals[debt["person_id"]] = totals.get(debt["person_id"], 0) + sign * debt["cents"]
    return totals


class Records:
    def __init__(self):
        self.items = {}
        self.debts = {}
        self.lock = threading.Lock()

    def add_item(self, kind: str, text: str, person_id: str, url: str = "") -> dict:
        item = {"id": new_id(), "kind": kind, "text": text, "person_id": person_id or None, "url": url, "time": now_utc()}
        with self.lock:
            self.items[item["id"]] = item
        return item

    def list_items(self) -> list[dict]:
        with self.lock:
            return sorted(self.items.values(), key=lambda item: item["time"])

    def get_item(self, item_id: str) -> dict | None:
        with self.lock:
            return self.items.get(item_id)

    def forget_item(self, item_id: str) -> bool:
        with self.lock:
            return self.items.pop(item_id, None) is not None

    def add_debt(self, person_id: str, cents: int, direction: str, what: str, day: dt.date) -> dict:
        debt = {"id": new_id(), "person_id": person_id, "cents": cents, "direction": direction, "what": what,
                "day": day, "settled": False, "time": now_utc()}
        with self.lock:
            self.debts[debt["id"]] = debt
        return debt

    def list_debts(self) -> list[dict]:
        with self.lock:
            return sorted(self.debts.values(), key=lambda debt: (debt["day"], debt["time"]))

    def get_debt(self, debt_id: str) -> dict | None:
        with self.lock:
            return self.debts.get(debt_id)

    def settle(self, debt_id: str) -> bool:
        with self.lock:
            debt = self.debts.get(debt_id)
            if debt is None or debt["settled"]:
                return False
            debt["settled"] = True
            return True

    def totals(self) -> dict[str, int]:
        return net_by_person(self.list_debts())

    def clear(self) -> None:
        with self.lock:
            self.items, self.debts = {}, {}


class PostgresRecords:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def run(self, sql: str, values=None):
        with db.connect(self.url) as connection:
            return connection.execute(sql, values)

    def add_item(self, kind: str, text: str, person_id: str, url: str = "") -> dict:
        item = {"id": new_id(), "kind": kind, "text": text, "person_id": person_id or None, "url": url, "time": now_utc()}
        self.run("INSERT INTO items (id, kind, text, person_id, url, time) "
                 "VALUES (%(id)s, %(kind)s, %(text)s, %(person_id)s, %(url)s, %(time)s)", item)
        return item

    def list_items(self) -> list[dict]:
        return self.run("SELECT * FROM items ORDER BY time").fetchall()

    def get_item(self, item_id: str) -> dict | None:
        return self.run("SELECT * FROM items WHERE id = %s", [item_id]).fetchone()

    def forget_item(self, item_id: str) -> bool:
        return self.run("DELETE FROM items WHERE id = %s", [item_id]).rowcount == 1

    def add_debt(self, person_id: str, cents: int, direction: str, what: str, day: dt.date) -> dict:
        debt = {"id": new_id(), "person_id": person_id, "cents": cents, "direction": direction, "what": what,
                "day": day, "settled": False, "time": now_utc()}
        self.run("INSERT INTO ledger (id, person_id, cents, direction, what, day, settled, time) VALUES "
                 "(%(id)s, %(person_id)s, %(cents)s, %(direction)s, %(what)s, %(day)s, %(settled)s, %(time)s)", debt)
        return debt

    def list_debts(self) -> list[dict]:
        return self.run("SELECT * FROM ledger ORDER BY day, time").fetchall()

    def get_debt(self, debt_id: str) -> dict | None:
        return self.run("SELECT * FROM ledger WHERE id = %s", [debt_id]).fetchone()

    def settle(self, debt_id: str) -> bool:
        return self.run("UPDATE ledger SET settled = true WHERE id = %s AND NOT settled", [debt_id]).rowcount == 1

    def totals(self) -> dict[str, int]:
        rows = self.run(
            "SELECT person_id, SUM(CASE WHEN direction = 'they_owe' THEN cents ELSE -cents END)::bigint AS net "
            "FROM ledger WHERE NOT settled GROUP BY person_id"
        ).fetchall()
        return {row["person_id"]: int(row["net"]) for row in rows}

    def clear(self) -> None:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM items")
            connection.execute("DELETE FROM ledger")


records = PostgresRecords(DATABASE_URL) if DATABASE_URL else Records()
