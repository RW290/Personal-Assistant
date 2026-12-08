"""The people I know and how they connect: names and relationships only. Notes about people come later, encrypted. In Postgres when DATABASE_URL is set, else in memory."""
from __future__ import annotations
import datetime as dt
import secrets
import threading

from backend.core import db
from backend.core.config import DATABASE_URL
from backend.core.vault import vault

MAX_PEOPLE = 300
MAX_LINKS = 600
MAX_NAME = 80
MAX_RELATION = 120
MAX_NOTE = 500
MAX_NOTES = 1000


def new_id() -> str:
    return secrets.token_hex(4)


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class People:
    def __init__(self):
        self.people = {}
        self.links = {}
        self.notes = {}
        self.lock = threading.Lock()

    def add(self, name: str, relation: str) -> dict:
        person = {"id": new_id(), "name": name, "relation": relation, "time": now_utc()}
        with self.lock:
            self.people[person["id"]] = person
        return person

    def list(self) -> list[dict]:
        with self.lock:
            return sorted(self.people.values(), key=lambda person: person["time"])

    def get(self, person_id: str) -> dict | None:
        with self.lock:
            return self.people.get(person_id)

    def change(self, person_id: str, name: str, relation: str) -> bool:
        with self.lock:
            if person_id not in self.people:
                return False
            self.people[person_id].update(name=name, relation=relation)
            return True

    def forget(self, person_id: str) -> bool:
        with self.lock:
            if self.people.pop(person_id, None) is None:
                return False
            self.links = {key: link for key, link in self.links.items() if person_id not in (link["a"], link["b"])}
            self.notes = {key: note for key, note in self.notes.items() if note["person_id"] != person_id}
            return True

    def add_note(self, person_id: str, sealed: str) -> dict:
        note = {"id": new_id(), "person_id": person_id, "sealed": sealed, "time": now_utc()}
        with self.lock:
            self.notes[note["id"]] = note
        return note

    def list_notes(self) -> list[dict]:
        with self.lock:
            return sorted(self.notes.values(), key=lambda note: note["time"])

    def forget_note(self, note_id: str) -> bool:
        with self.lock:
            return self.notes.pop(note_id, None) is not None

    def link(self, a: str, b: str, relation: str) -> dict:
        found = {"id": new_id(), "a": a, "b": b, "relation": relation, "time": now_utc()}
        with self.lock:
            self.links[found["id"]] = found
        return found

    def list_links(self) -> list[dict]:
        with self.lock:
            return sorted(self.links.values(), key=lambda link: link["time"])

    def unlink(self, link_id: str) -> bool:
        with self.lock:
            return self.links.pop(link_id, None) is not None

    def clear(self) -> None:
        with self.lock:
            self.people, self.links, self.notes = {}, {}, {}


class PostgresPeople:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def run(self, sql: str, values=None):
        with db.connect(self.url) as connection:
            return connection.execute(sql, values)

    def add(self, name: str, relation: str) -> dict:
        person = {"id": new_id(), "name": name, "relation": relation, "time": now_utc()}
        self.run("INSERT INTO people (id, name, relation, time) VALUES (%(id)s, %(name)s, %(relation)s, %(time)s)", person)
        return person

    def list(self) -> list[dict]:
        return self.run("SELECT * FROM people ORDER BY time").fetchall()

    def get(self, person_id: str) -> dict | None:
        return self.run("SELECT * FROM people WHERE id = %s", [person_id]).fetchone()

    def change(self, person_id: str, name: str, relation: str) -> bool:
        return self.run("UPDATE people SET name = %s, relation = %s WHERE id = %s", [name, relation, person_id]).rowcount == 1

    def forget(self, person_id: str) -> bool:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM people_links WHERE a = %s OR b = %s", [person_id, person_id])
            connection.execute("DELETE FROM people_notes WHERE person_id = %s", [person_id])
            return connection.execute("DELETE FROM people WHERE id = %s", [person_id]).rowcount == 1

    def link(self, a: str, b: str, relation: str) -> dict:
        found = {"id": new_id(), "a": a, "b": b, "relation": relation, "time": now_utc()}
        self.run("INSERT INTO people_links (id, a, b, relation, time) VALUES (%(id)s, %(a)s, %(b)s, %(relation)s, %(time)s)", found)
        return found

    def list_links(self) -> list[dict]:
        return self.run("SELECT * FROM people_links ORDER BY time").fetchall()

    def unlink(self, link_id: str) -> bool:
        return self.run("DELETE FROM people_links WHERE id = %s", [link_id]).rowcount == 1

    def add_note(self, person_id: str, sealed: str) -> dict:
        note = {"id": new_id(), "person_id": person_id, "sealed": sealed, "time": now_utc()}
        self.run("INSERT INTO people_notes (id, person_id, sealed, time) VALUES (%(id)s, %(person_id)s, %(sealed)s, %(time)s)", note)
        return note

    def list_notes(self) -> list[dict]:
        return self.run("SELECT * FROM people_notes ORDER BY time").fetchall()

    def forget_note(self, note_id: str) -> bool:
        return self.run("DELETE FROM people_notes WHERE id = %s", [note_id]).rowcount == 1

    def clear(self) -> None:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM people_notes")
            connection.execute("DELETE FROM people_links")
            connection.execute("DELETE FROM people")


people = PostgresPeople(DATABASE_URL) if DATABASE_URL else People()


def describe_link(link: dict, by_id: dict) -> str:
    return f"{by_id[link['a']]['name']} and {by_id[link['b']]['name']}: {link['relation']}"


def context() -> str:
    everyone = people.list()
    if not everyone:
        return ""
    by_id = {person["id"]: person for person in everyone}
    lines = [f"[{p['id']}] {p['name']}" + (f": {p['relation']}" if p["relation"] else "") for p in everyone]
    links = [f"[{link['id']}] {describe_link(link, by_id)}" for link in people.list_links()
             if link["a"] in by_id and link["b"] in by_id]
    text = "People they know, as [id] name: who they are to them.\n" + "\n".join(lines)
    if links:
        text += "\n\nHow those people connect to each other, as [id] person and person: how.\n" + "\n".join(links)
    notes = [note for note in people.list_notes() if note["person_id"] in by_id]
    if notes:
        opened = [(note, vault.read(note["sealed"])) for note in notes]
        if any(text_ is None for _, text_ in opened):
            text += (
                f"\n\nThey have {len(notes)} private notes about these people, locked right now. If a question needs "
                "them, say in one sentence that their notes are locked and they can unlock them with Face ID on the "
                "Memory screen of the web app. Never guess what the notes say."
            )
        else:
            text += "\n\nTheir private notes about these people, as name: note.\n" + "\n".join(
                f"{by_id[note['person_id']]['name']}: {text_}" for note, text_ in opened
            )
    return text
