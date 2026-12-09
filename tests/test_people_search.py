"""Past 15 people, only the people and notes a request names or is closest to are sent, found by embeddings."""
import unittest
from unittest import mock

from backend.core import people as people_module
from backend.core.people import People
from tests import fake_embeddings

FRIENDS = [("Priya Raman", "my manager at work"), ("Theo Lindqvist", "climbing partner"), ("Maya Okafor", "my sister")]
FILLER = [(f"Person{n} Example", f"someone from book club number {n}") for n in range(20)]


class PeopleSearch(unittest.TestCase):
    def setUp(self):
        self.store = People()
        self.unlocked = True
        fake_embeddings.reset(available=True)
        self.addCleanup(fake_embeddings.reset)
        for target, name, value in (
            (people_module, "people", self.store),
            (people_module, "EMBEDDINGS", fake_embeddings),
            (people_module.vault, "read", lambda sealed: sealed.removeprefix("sealed:") if self.unlocked else None),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)

    def add(self, pairs):
        return {name: self.store.add(name, relation) for name, relation in pairs}

    def test_a_few_people_are_all_sent_with_no_search(self):
        self.add(FRIENDS)

        text = people_module.context("what should I get Maya for her birthday?")

        self.assertTrue(all(name in text for name, _ in FRIENDS))
        self.assertEqual(fake_embeddings.ASKED, [])

    def test_past_15_it_sends_who_the_request_names_and_the_closest(self):
        found = self.add(FRIENDS + FILLER)

        text = people_module.context("what should I get Maya for her birthday?")

        self.assertIn(f"[{found['Maya Okafor']['id']}] Maya Okafor: my sister", text)
        self.assertTrue(text.startswith("They know 23 people."))
        self.assertLess(text.count("\n["), 12)

    def test_closeness_finds_someone_the_request_doesnt_name(self):
        self.add(FRIENDS + FILLER)

        text = people_module.context("who is my climbing partner again?")

        self.assertIn("Theo Lindqvist", text)

    def test_links_are_sent_only_between_people_who_are_sent(self):
        found = self.add(FRIENDS + FILLER)
        self.store.link(found["Maya Okafor"]["id"], found["Theo Lindqvist"]["id"], "partners")
        self.store.link(found["Person18 Example"]["id"], found["Person19 Example"]["id"], "cousins")

        text = people_module.context("is Maya seeing Theo this weekend?")

        self.assertIn("Maya Okafor and Theo Lindqvist: partners", text)
        self.assertNotIn("cousins", text)

    def test_vectors_are_kept_so_the_next_request_embeds_only_itself(self):
        self.add(FRIENDS + FILLER)
        people_module.context("Maya?")

        people_module.context("Theo?")

        self.assertEqual(fake_embeddings.ASKED[-1], ["Theo?"])

    def test_changing_someone_makes_their_vector_again(self):
        found = self.add(FRIENDS + FILLER)
        people_module.context("Maya?")
        self.store.change(found["Maya Okafor"]["id"], "Maya Okafor", "my older sister")

        people_module.context("Theo?")

        self.assertEqual(fake_embeddings.ASKED[-1], ["Theo?", "Maya Okafor: my older sister"])

    def test_an_unlocked_note_close_to_the_request_brings_its_person(self):
        found = self.add(FRIENDS + FILLER)
        self.store.add_note(found["Priya Raman"]["id"], "sealed:allergic to peanuts, so no peanut snacks at the offsite")

        text = people_module.context("planning snacks for the offsite, anything to avoid?")

        self.assertIn("Priya Raman: allergic to peanuts", text)
        self.assertIn("Priya Raman: my manager at work", text)

    def test_while_locked_notes_are_never_embedded_and_only_counted(self):
        found = self.add(FRIENDS + FILLER)
        self.store.add_note(found["Priya Raman"]["id"], "sealed:allergic to peanuts")
        self.unlocked = False

        text = people_module.context("what is Priya allergic to?")

        self.assertIn("1 private notes about these people, locked right now", text)
        self.assertNotIn("peanuts", " ".join(" ".join(batch) for batch in fake_embeddings.ASKED))

    def test_if_embeddings_fail_everyone_is_sent(self):
        self.add(FRIENDS + FILLER)
        fake_embeddings.FAIL = True

        text = people_module.context("Maya?")

        self.assertTrue(text.startswith("People they know"))
        self.assertIn("Person19 Example", text)


if __name__ == "__main__":
    unittest.main()
