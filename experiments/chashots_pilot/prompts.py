# --- Ճաշոց pilot prompts (experiments/chashots_pilot/prompts.py) -------------------------
# ruff: noqa: F821  (a fragment: SYSTEM, PROMPTS and the rest are correct.py's names)
# Inserted into the pilot root's copy of correct.py by setup_root.py; never into this repo's.
# v4 and v4-all name the Տօնացոյց and list its errors (tone and weekday codes), so the
# pilot asks with the same rules and image instructions, the book's own description, and
# only the conventions seen on this book's pages. Same structure, so a result compares.
JASHOTS_SYSTEM = SYSTEM.replace(
    "printed in Bolorgir script, from a 1915 Jerusalem edition of the Tonatsuyts (a liturgical "
    "calendar and lectionary)",
    "printed in a slanted Armenian book type, from a 1967 Jerusalem edition of the Chashots "
    "(the lectionary: the Scripture readings of the Divine Liturgy through the year, with "
    "short rubrics and headings)",
)
assert JASHOTS_SYSTEM != SYSTEM, "the Tonatsuyts sentence of SYSTEM changed"
JASHOTS_NOTES = (
    "\n\nCONVENTIONS OF THIS BOOK. Fix these even where both readings agree, but only when the "
    "result is a correct Grabar word or the book's standard form. The goal is correct Grabar "
    "exactly as printed, never modern spelling.\n"
    "1. Most of the text is Scripture; the readings are introduced by short headings that name "
    "the book and give a citation such as `Գլ. Ա. 23.` (chapter as a letter-numeral, verse in "
    "digits). Keep citations exactly as printed.\n"
    "2. The text has no Latin letters: a Latin letter is always a misread Armenian one.\n"
    "3. The preposition ի standing alone is printed with an apostrophe before it: ՚ի. One OCR "
    "reading often drops it (ի → ՚ի) or writes it as ' (keep the apostrophe as given)."
)
PROMPTS["jv3"] = JASHOTS_SYSTEM + JASHOTS_NOTES  # no images: the cheapest arm (2026-12-21)
PROMPTS["jv4"] = JASHOTS_SYSTEM + JASHOTS_NOTES + LINE_IMAGES
PROMPTS["jv4-all"] = JASHOTS_SYSTEM + JASHOTS_NOTES + ALL_LINE_IMAGES
WITH_IMAGES["jv4"] = WITH_IMAGES["v4"]
WITH_IMAGES["jv4-all"] = WITH_IMAGES["v4-all"]
# jv5 = jv4 + this book's errors, as the engines make them on the pilot's pages (2026-12-21).
# Letters only (the base rules leave punctuation and marks alone). Drawn from the pilot's
# pages, so the A/B is scored on lines that informed it: read its gain as an upper bound.
JASHOTS_ERRORS = (
    "\n4. Look-alike letters of this type that the OCR confuses: ղ/զ, դ/գ, ա/տ/ս, բ/ք. Decide "
    "each from the image and from the word: the result must be a correct Grabar word.\n"
    "5. A doubled letter is printed as two letters: keep both where the image shows them.\n"
    "6. Transcribe what is printed, even where it differs from the Bible text you know."
)
PROMPTS["jv5"] = JASHOTS_SYSTEM + JASHOTS_NOTES + JASHOTS_ERRORS + LINE_IMAGES
WITH_IMAGES["jv5"] = WITH_IMAGES["v4"]
# --- end of the pilot prompts ---------------------------------------------------------------
