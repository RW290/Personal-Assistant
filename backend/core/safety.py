"""The two brakes: a kill switch that stops every write, and a monthly cost cap counted from each Claude reply.
In Postgres when DATABASE_URL is set, else in memory."""
import datetime as dt
import logging
import threading

from backend.core import db
from backend.core.config import COST_CAP_DOLLARS, DATABASE_URL

log = logging.getLogger("assistant")

# Dollars per million tokens: input, output, cache read, cache write (list prices, Dec 2026).
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
}
SEARCH_DOLLARS = 0.01
WRITES_OFF = (
    "Changes are turned off right now (the kill switch in the web app's menu), so nothing can be proposed. "
    "Calling the tool again won't help: tell the user, and that they can turn changes back on in the menu."
)


class CapReached(Exception):
    pass


def month(now: dt.datetime | None = None) -> str:
    return f"{(now or dt.datetime.now(dt.timezone.utc)):%Y-%m}"


def cost(model: str, usage) -> float:
    if usage is None:
        return 0.0
    price_in, price_out, price_read, price_write = PRICES.get(model, PRICES["claude-opus-5-5"])
    tokens = lambda name: getattr(usage, name, 0) or 0
    searches = getattr(getattr(usage, "server_tool_use", None), "web_search_requests", 0) or 0
    return (
        tokens("input_tokens") * price_in + tokens("output_tokens") * price_out
        + tokens("cache_read_input_tokens") * price_read + tokens("cache_creation_input_tokens") * price_write
    ) / 1_000_000 + searches * SEARCH_DOLLARS


class Safety:
    def __init__(self):
        self.writes = True
        self.spent = {}
        self.lock = threading.Lock()

    def writes_on(self) -> bool:
        return self.writes

    def set_writes(self, on: bool) -> None:
        self.writes = on

    def add_spend(self, key: str, dollars: float) -> None:
        with self.lock:
            self.spent[key] = self.spent.get(key, 0.0) + dollars

    def spent_in(self, key: str) -> float:
        return self.spent.get(key, 0.0)


class PostgresSafety:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def writes_on(self) -> bool:
        with db.connect(self.url) as connection:
            row = connection.execute("SELECT value FROM settings WHERE key = 'writes'").fetchone()
        return row is None or row["value"] == "on"

    def set_writes(self, on: bool) -> None:
        with db.connect(self.url) as connection:
            connection.execute(
                "INSERT INTO settings (key, value) VALUES ('writes', %s) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                ["on" if on else "off"],
            )

    def add_spend(self, key: str, dollars: float) -> None:
        with db.connect(self.url) as connection:
            connection.execute(
                "INSERT INTO spending (month, dollars) VALUES (%s, %s) "
                "ON CONFLICT (month) DO UPDATE SET dollars = spending.dollars + EXCLUDED.dollars",
                [key, dollars],
            )

    def spent_in(self, key: str) -> float:
        with db.connect(self.url) as connection:
            row = connection.execute("SELECT dollars FROM spending WHERE month = %s", [key]).fetchone()
        return float(row["dollars"]) if row else 0.0


safety = PostgresSafety(DATABASE_URL) if DATABASE_URL else Safety()


def record(model: str, usage) -> None:
    dollars = cost(model, usage)
    if dollars:
        safety.add_spend(month(), dollars)


def check_cap() -> None:
    if COST_CAP_DOLLARS and safety.spent_in(month()) >= COST_CAP_DOLLARS:
        log.warning("safety: the monthly cost cap is reached")
        raise CapReached(
            f"This month's spending cap of ${COST_CAP_DOLLARS:g} is reached, so it won't ask Claude again until next "
            "month, or until COST_CAP_DOLLARS is raised."
        )


def report() -> dict:
    return {"writes": safety.writes_on(), "month": month(), "spent": round(safety.spent_in(month()), 4),
            "cap": COST_CAP_DOLLARS}
