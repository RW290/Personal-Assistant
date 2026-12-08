"""Measures memory search: for 20 questions with a known answer, how often the right memory is the closest, and in the top 3.

Run it with: python scripts/recall_eval.py
It needs OPENAI_API_KEY in .env (and OPENAI_BASE_URL for a gateway) and sends one request, which costs a small fraction of a cent.
Every person and fact here is made up."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.core import recall
from backend.services import embeddings

MEMORIES = [
    "I don't eat shellfish",
    "My sister Maya lives in Chicago",
    "My dentist is Dr. Okafor on Elm Street",
    "I run on Tuesday and Thursday mornings",
    "My car is a blue hatchback",
    "My favorite coffee order is a flat white",
    "I'm learning to play the cello",
    "My landlord is Priya Raman",
    "My brother Leo is getting married in June",
    "I'm allergic to penicillin",
    "My gym locker is number 214",
    "I grew up in Tucson",
    "My manager at work is Dana Whitfield",
    "I prefer window seats on flights",
    "My dog Biscuit sees the vet at Maple Animal Clinic",
    "I'm saving for a trip to Portugal",
    "My best friend from college is Sam Ortega",
    "I take the 8:15 train to work",
    "My mom's birthday is September 9",
    "I'm reading one novel a month this year",
    "My apartment lease ends in August",
    "I like Thai food best, especially green curry",
    "My team's standup is at 9:30 every weekday",
    "I wear a size 10 running shoe",
    "My partner Jordan is vegetarian",
]
QUESTIONS = [
    ("Is there any seafood I should avoid ordering?", 0),
    ("Which city is my sister in?", 1),
    ("Who do I see about my teeth?", 2),
    ("When do I go jogging?", 3),
    ("What do I drive?", 4),
    ("What should you get me from the cafe?", 5),
    ("Which instrument am I practicing?", 6),
    ("Who do I pay rent to?", 7),
    ("Whose wedding is coming up this summer?", 8),
    ("Which medicine can't I take?", 9),
    ("Where do I keep my stuff at the gym?", 10),
    ("Where am I from originally?", 11),
    ("Who is my boss?", 12),
    ("Where do I like to sit on a plane?", 13),
    ("Where does my pet get checkups?", 14),
    ("What vacation am I putting money aside for?", 15),
    ("Who was I closest to at university?", 16),
    ("How do I commute in the morning?", 17),
    ("When should I call my mother to wish her well?", 18),
    ("What kind of dinner would my partner not eat?", 24),
]


def main() -> None:
    if not embeddings.available():
        sys.exit("OPENAI_API_KEY is not set in .env, so there is nothing to measure.")
    try:
        vectors = embeddings.embed(MEMORIES + [question for question, _ in QUESTIONS])
    except embeddings.EmbeddingError as error:
        sys.exit(
            f"The embeddings call to {embeddings.URL} failed ({error.kind}). status_401: the key isn't one for "
            f"that address. status_400 or status_404: it may not offer a model named {embeddings.MODEL}; "
            "set EMBEDDING_MODEL in .env to a name it lists."
        )
    items = [{"text": text, "embedding": vector} for text, vector in zip(MEMORIES, vectors)]

    first, top_three = 0, 0
    for (question, expected), vector in zip(QUESTIONS, vectors[len(MEMORIES):]):
        found = [item["text"] for item in recall.closest(vector, items, 3)]
        first += found[0] == MEMORIES[expected]
        top_three += MEMORIES[expected] in found
        if MEMORIES[expected] not in found:
            print(f"Missed: {question}\n  wanted: {MEMORIES[expected]}\n  got:    {found}")

    print(f"{len(MEMORIES)} memories, {len(QUESTIONS)} questions, model {embeddings.MODEL}")
    print(f"The right memory was the closest one: {first} of {len(QUESTIONS)}")
    print(f"The right memory was in the top 3:    {top_three} of {len(QUESTIONS)}")


if __name__ == "__main__":
    main()
