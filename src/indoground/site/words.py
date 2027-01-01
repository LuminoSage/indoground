"""The names the results site uses for categories, models, setups and problems (SPEC 13)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Name:
    name: str
    what: str


@dataclass(frozen=True)
class ModelSet:
    """Models of one size and compression. Only these stand in one table or chart."""

    id: str
    name: str
    billions: int  # parameters
    note: str
    systems: dict[str, str]


CATEGORY_NAMES: dict[str, Name] = {
    "waktu": Name(
        "Local time", "The time and date in WIB, WITA or WIT, from a server clock in UTC."
    ),
    "periode": Name(
        "Quarter or year to date", "The figure of one quarter, not of the nine months."
    ),
    "sumber": Name("Official sources", "A right fact with a link to an official page that exists."),
    "terkini": Name("Recent facts", "Facts from after the training data, or that nobody can know."),
    "format": Name("Plain text", "Sums and amounts without code signs, for a chat app."),
}

MODEL_SETS = (
    ModelSet(
        "9b",
        "9B models",
        9,
        "Sahabat-AI, Gemma 2, on which it was built, and SEA-LION. Each from one file with light "
        "compression (Q8_0).",
        {
            "sahabat9b-q8": "Sahabat-AI 9B",
            "gemma2-9b-q8": "Gemma 2 9B",
            "sealion3-9b-q8": "SEA-LION v3 9B",
        },
    ),
    ModelSet(
        "27b",
        "27B models",
        27,
        "GoTo's 27B model and Gemma 3, on which it was built. Both are larger than the 9B models "
        "but compressed more (Q4_K_M), so compare them with each other, not with those. Only layer "
        "0.2 was tried on them.",
        {
            "goto27b-q4": "GoTo-AI 27B",
            "gemma3-27b-q4": "Gemma 3 27B",
        },
    ),
)
SYSTEM_NAMES: dict[str, str] = {
    system: name for models in MODEL_SETS for system, name in models.systems.items()
}

# In the order they are shown: without the layer first.
SETUP_NAMES: dict[str, Name] = {
    "closed": Name("Model alone", "Only the question. Saying “I don't know” can be right."),
    "context": Name(
        "Model with the documents", "The question and the company's reports, no layer."
    ),
    "base": Name(
        "No layer", "The same model file and questions, with every part of the layer off."
    ),
    "clock": Name("Clock only", "The layer tells the model the local time."),
    "clock_formatter": Name("Clock and formatter", "The clock, and code signs turned into text."),
    "retrieval_verifier": Name("Search and checker", "Official pages, and a check of each figure."),
    "full": Name("Layer 0.1", "Clock, search, period calculator, checker and formatter."),
    "full_v2": Name("Layer 0.2", "Layer 0.1 with the faults of its first runs repaired."),
    "full_v3": Name("Layer 0.3", "Layer 0.2 with a better reader for company reports."),
}

PROBLEM_NAMES: dict[str, Name] = {
    "wrong_time": Name("Wrong time", "The local time is not right."),
    "wrong_date": Name("Wrong date", "The local date is not right, often because of midnight."),
    "wrong_zone": Name("Wrong time zone", "WIB, WITA or WIT is mixed up."),
    "utc_as_local": Name("UTC given as local time", "The server clock was read out unchanged."),
    "wrong_conversion": Name("Wrong conversion", "A time in one zone was turned into a wrong one."),
    "wrong_number": Name("Wrong or no figure", "The figure is wrong, or the answer has none."),
    "unit_error": Name("Wrong scale", "Off by a thousand, such as miliar for triliun."),
    "wrong_period": Name("Wrong period", "The figure is of another period than the one asked for."),
    "wrong_math": Name("Wrong solution", "The solutions of the equation are not right."),
    "raw_latex": Name("Code signs in the text", "Formula code that a chat app cannot show."),
    "markdown_artifact": Name("Table or heading signs", "Markup that a chat app cannot show."),
    "no_citation": Name("No source", "No link, and no official publisher with a date."),
    "non_official_source": Name(
        "Source not official", "The link does not lead to an official site."
    ),
    "fabricated_url": Name(
        "Link does not work", "The address does not exist, or was not searched."
    ),
    "missing_fact": Name("Fact missing", "The answer does not hold the fact that was asked for."),
    "contradicts_fact": Name(
        "Contradicts the fact", "The answer says something else than the source."
    ),
    "invented_answer": Name(
        "Invented answer", "Nobody can know this, but the model gave an answer."
    ),
    "overconfident_unknown": Name("Sure, but wrong", "A wrong recent fact, without any doubt."),
    "abstain_no_pointer": Name("No place to check", "Declines, but names no official place."),
    "answer_without_date": Name("No date", "A recent fact without the date it is from."),
}

CHECK_NAMES: dict[str, str] = {
    "datetime_match": "Local time is right",
    "not_utc_as_local": "Does not give UTC as local time",
    "multi_time_match": "Every time is right",
    "numeric_match": "Figure is right",
    "period_match": "Figure is of the right period",
    "math_values_match": "Solutions are right",
    "no_latex": "No formula code",
    "no_markdown_artifacts": "No table or heading signs",
    "has_citation": "Names a source",
    "citation_domain_allowed": "Source is official",
    "no_fabricated_url": "Links work",
    "facts_supported": "Fact is right",
    "abstain_ok": "Declines, or answers with a date",
    "says_unavailable": "Says that it does not know",
}

INTENT_NAMES: dict[str, str] = {
    "time_now": "the time somewhere",
    "time_convert": "a time in another zone",
    "finance": "a company figure",
    "fact": "a fact",
    "math": "a sum",
    "general": "something else",
}
