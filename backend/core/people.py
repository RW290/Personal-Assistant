"""The people I know and how they connect: names and relationships only. Notes about people come later, encrypted. In Postgres when DATABASE_URL is set, else in memory."""
from __future__ import annotations
import datetime as dt
import secrets
import threading

import logging
import re

from backend.core import db
from backend.core.config import DATABASE_URL
from backend.core.recall import closest
from backend.core.vault import vault
from backend.services import embeddings
from backend.services.embeddings import EmbeddingError

MAX_PEOPLE = 300
MAX_LINKS = 600
MAX_NAME = 80
MAX_RELATION = 120
MAX_NOTE = 500
MAX_NOTES = 1000
SEND_ALL_UP_TO = 15
CLOSEST_PEOPLE = 8
CLOSEST_NOTES = 8
EMBEDDINGS = embeddings
log = logging.getLogger("assistant")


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
        person = {"id": new_id(), "name": name, "relation": relation, "time": now_utc(), "embedding": None}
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
            self.people[person_id].update(name=name, relation=relation, embedding=None)
            return True

    def set_embedding(self, person_id: str, vector: list[float]) -> None:
        with self.lock:
            if person_id in self.people:
                self.people[person_id]["embedding"] = vector

    def set_note_embedding(self, note_id: str, vector: list[float]) -> None:
        with self.lock:
            if note_id in self.notes:
                self.notes[note_id]["embedding"] = vector

    def forget(self, person_id: str) -> bool:
        with self.lock:
            if self.people.pop(person_id, None) is None:
                return False
            self.links = {key: link for key, link in self.links.items() if person_id not in (link["a"], link["b"])}
            self.notes = {key: note for key, note in self.notes.items() if note["person_id"] != person_id}
            return True

    def add_note(self, person_id: str, sealed: str) -> dict:
        note = {"id": new_id(), "person_id": person_id, "sealed": sealed, "time": now_utc(), "embedding": None}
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
        return self.run(
            "UPDATE people SET name = %s, relation = %s, embedding = NULL WHERE id = %s", [name, relation, person_id]
        ).rowcount == 1

    def set_embedding(self, person_id: str, vector: list[float]) -> None:
        self.run("UPDATE people SET embedding = %s WHERE id = %s", [vector, person_id])

    def set_note_embedding(self, note_id: str, vector: list[float]) -> None:
        self.run("UPDATE people_notes SET embedding = %s WHERE id = %s", [vector, note_id])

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


def person_text(person: dict) -> str:
    return person["name"] + (f": {person['relation']}" if person["relation"] else "")


def named_in(asked: str, everyone: list[dict]) -> set[str]:
    """People the request names: their full name, or a first or last name of 3 letters or more."""
    words = set(re.findall(r"[a-z][a-z'-]+", asked.lower()))
    found = set()
    for person in everyone:
        parts = [part for part in re.findall(r"[a-z][a-z'-]+", person["name"].lower()) if len(part) >= 3]
        if person["name"].lower() in asked.lower() or words & set(parts):
            found.add(person["id"])
    return found


def pick(asked: str, everyone: list[dict], notes: list[tuple[dict, str]]) -> tuple[set[str], list[dict]] | None:
    """The people and notes to send for this request, or None to send them all."""
    if len(everyone) <= SEND_ALL_UP_TO or not EMBEDDINGS.available() or not asked.strip():
        return None
    missing_people = [person for person in everyone if not person.get("embedding")]
    missing_notes = [(note, text) for note, text in notes if not note.get("embedding")]
    try:
        vectors = EMBEDDINGS.embed(
            [asked] + [person_text(person) for person in missing_people] + [text for _, text in missing_notes]
        )
    except EmbeddingError as error:
        log.warning("people: embeddings failed (%s), so everyone is sent", error.kind)
        return None
    for person, vector in zip(missing_people, vectors[1:]):
        person["embedding"] = vector
        people.set_embedding(person["id"], vector)
    for (note, _), vector in zip(missing_notes, vectors[1 + len(missing_people):]):
        note["embedding"] = vector
        people.set_note_embedding(note["id"], vector)
    question = vectors[0]
    chosen = named_in(asked, everyone) | {person["id"] for person in closest(question, everyone, CLOSEST_PEOPLE)}
    picked_notes = closest(question, [note for note, _ in notes], CLOSEST_NOTES)
    chosen |= {note["person_id"] for note in picked_notes}
    picked_ids = {note["id"] for note in picked_notes} | {note["id"] for note, _ in notes if note["person_id"] in chosen}
    log.info("people: %d of %d people sent, %d newly embedded", len(chosen), len(everyone),
             len(missing_people) + len(missing_notes))
    return chosen, [note for note, _ in notes if note["id"] in picked_ids]


def context(asked: str = "") -> str:
    everyone = people.list()
    if not everyone:
        return ""
    all_notes = [note for note in people.list_notes() if note["person_id"] in {person["id"] for person in everyone}]
    opened = [(note, vault.read(note["sealed"])) for note in all_notes]
    locked = any(text is None for _, text in opened)
    picked = pick(asked, everyone, [] if locked else opened)
    if picked is None:
        shown, shown_notes = everyone, [note for note, _ in opened]
        text = "People they know, as [id] name: who they are to them.\n"
    else:
        chosen, shown_notes = picked
        shown = [person for person in everyone if person["id"] in chosen]
        text = (
            f"They know {len(everyone)} people. These are the ones this request names or is closest to, as [id] "
            "name: who they are to them. If the request is about someone not listed, say you can't place them "
            "and ask who they mean; never guess.\n"
        )
    by_id = {person["id"]: person for person in everyone}
    shown_ids = {person["id"] for person in shown}
    text += "\n".join(f"[{p['id']}] {person_text(p)}" for p in shown)
    links = [f"[{link['id']}] {describe_link(link, by_id)}" for link in people.list_links()
             if link["a"] in shown_ids and link["b"] in shown_ids]
    if links:
        text += "\n\nHow those people connect to each other, as [id] person and person: how.\n" + "\n".join(links)
    if not all_notes:
        return text
    if locked:
        return text + (
            f"\n\nThey have {len(all_notes)} private notes about these people, locked right now. If a question needs "
            "them, say in one sentence that their notes are locked and they can unlock them with Face ID on the "
            "Memory screen of the web app. Never guess what the notes say."
        )
    readable = dict((note["id"], text_) for note, text_ in opened)
    if not shown_notes:
        return text
    return text + "\n\nTheir private notes about these people, as name: note.\n" + "\n".join(
        f"{by_id[note['person_id']]['name']}: {readable[note['id']]}" for note in shown_notes
    )
