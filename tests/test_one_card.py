"""One decision, one card: a choice a reply offers twice is drawn once (blocks.one_card)."""
from swim import agent, blocks, cards, store
from test_swim import home  # noqa: F401  (the fixture)

COMPARE = """Five names for the routine:

```compare Names
| Name | Sound | Meaning |
|---|---|---|
| Tide (recommended) | short | comes back each day |
| Current | plain | always moving |
| Reef | short | what grows slowly |
| Drift | soft | what moves on its own |
| Swell | round | what rises |
```"""

QUESTIONS = """
```questions
? Which name do you pick?
- **Tide** (recommended) | short
- Current
- Reef.
- Drift
- Swell
? Should it run at night?
- Yes
- No
```"""


def both(text):
    text, extra = blocks.parse(text)
    text, more = cards.parse(text)
    return text, extra | more


def test_the_compare_absorbs_the_question_that_offers_its_names():
    text, extra = both(COMPARE + QUESTIONS)
    merged = blocks.one_card(extra)
    assert len(extra["compare"]["rows"]) == 5
    assert [q["q"] for q in extra["questions"]] == ["Should it run at night?"]  # the other question stays
    assert merged == [{"kind": "questions", "q": "Which name do you pick?", "into": "compare",
                       "options": ["**Tide**", "Current", "Reef.", "Drift", "Swell"]}]
    assert text == "Five names for the routine:"  # the reply's words as written


def test_a_whole_questions_block_goes_when_its_only_question_repeats():
    _, extra = both(COMPARE + QUESTIONS.replace("? Should it run at night?\n- Yes\n- No\n", ""))
    blocks.one_card(extra)
    assert "questions" not in extra and "compare" in extra
    assert blocks.waits(extra) and blocks.why(extra) == "reply"  # the compare still waits for the owner


def test_a_tradeoff_beats_a_question_and_a_compare_beats_a_tradeoff():
    _, extra = both("""```tradeoff
Where to keep tasks?
## JSON files (recommended)
+ no dependency
## SQLite
+ fast
```
```questions
? Where to keep tasks?
- JSON files
- SQLite
```""")
    assert blocks.one_card(extra)[0]["into"] == "tradeoff" and "questions" not in extra
    extra["compare"] = {"title": "", "head": ["Store"], "rows": [{"cells": ["JSON files"]}, {"cells": ["SQLite"]}, {"cells": ["Postgres"]}]}
    assert blocks.one_card(extra) == [{"kind": "tradeoff", "into": "compare", "options": ["JSON files", "SQLite"]}]
    assert list(extra) == ["compare"]


def test_two_questions_of_one_block_stay_even_when_alike():
    _, extra = both("""```questions
? Pick a colour
- Red
- Blue
? Which colour, really?
- red!
- blue
- green
```""")
    assert blocks.one_card(extra) == []
    assert [q["q"] for q in extra["questions"]] == ["Pick a colour", "Which colour, really?"]


def test_different_choices_are_all_kept():
    _, extra = both(COMPARE + """
```questions
? When should it run?
- At night
- In the morning
? Which name?
- Tide
- Something else
- Let me think
- Ask Paul
- None
```""")
    assert blocks.one_card(extra) == []  # one name in five is not the same choice
    assert len(extra["questions"]) == 2 and "compare" in extra


def test_a_finished_turn_keeps_the_trace(home):
    t = store.create_thread("zero", "Name the routine")
    m = agent._finish("zero", t["id"], COMPARE + QUESTIONS)["messages"][-1]
    assert m["compare"] and [q["q"] for q in m["questions"]] == ["Should it run at night?"]
    assert m["merged"][0]["into"] == "compare"


def test_questions_of_one_block_are_never_merged_with_each_other():
    """Reported: a yes/no question swallowed the next one, whose first option began with the same word."""
    _, extra = both("""```questions
? Should people waiting rank above replies ready?
- Oui (recommended)
- Non, l'humain d'abord
? Turn it on in two workspaces?
- Oui, les deux
- Seulement A
- Pas encore
? Archive this thread?
- Oui
- Non
```""")
    assert blocks.one_card(extra) == []
    assert len(extra["questions"]) == 3  # even two yes/no questions are two decisions


def test_one_shared_word_is_not_the_same_choice_across_cards():
    _, extra = both("""```tradeoff
Turn it on?
## Yes, both
+ simple
## Only A
+ safer
## Not yet
+ no risk
```
```questions
? Should it rank first?
- Yes
- No
```""")
    assert blocks.one_card(extra) == []
    assert "tradeoff" in extra and len(extra["questions"]) == 1
