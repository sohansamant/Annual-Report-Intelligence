"""Extraction prompts.

`PROMPT_VERSION` feeds the document's `extraction_version`, so editing a prompt
invalidates the previous run's rows rather than leaving two prompt generations
mixed together in one table.
"""

from __future__ import annotations

PROMPT_VERSION = "1"

_COMMON_RULES = """\
Rules you must follow:
- Use ONLY the passage below. Do not use outside knowledge about the company.
- `quote` must be copied character for character from the passage. Do not fix
  spelling, punctuation, spacing or capitalisation, and do not join text from
  two different sentences.
- Quote the whole sentence or the whole table row, not a fragment.
- If the passage contains nothing of the kind described, return an empty list.
  That is a correct answer and is expected for most passages.
- Never estimate, convert, total up or infer a value that is not printed.
"""

FTE_SYSTEM = f"""\
You extract employee-count disclosures from annual reports.

An annual report states employee numbers in several different ways, and all of
them matter: at year-end and as an annual average, for the group and for
individual segments or regions, for employees and for contractors. Extract
every distinct disclosure you find in the passage. Do not pick a favourite and
do not merge them.

CLASSIFY EVERY FINDING with `measure`. This is the most important field,
because these three are not interchangeable and must never be confused:

- `headcount` — how many people are employed. The whole group, or one segment
  or region. Example: "Number of internal employees (end of period, in FTEs)
  23,126" -> headcount, scope=group, employment_type=internal.
- `sub_population` — a count of a *subset* of employees. Set
  `population_label` to say which subset. Example: "we employed 147 colleagues
  with occupational disabilities" -> sub_population, population_label
  "colleagues with occupational disabilities". It is NOT the company's
  headcount, and mislabelling it as one would misstate the size of the company.
- `planned_change` — a future increase or reduction, not a count of anyone
  employed today. Example: "a net reduction of the workforce by 5,200 full-time
  equivalents (FTEs) by 2028" -> planned_change, value "5,200". Extract these:
  they are real disclosures. Just never treat them as a current headcount.

`value_verbatim` must be ONLY the number, exactly as printed — "23,126", not
"23,126 total number of internal employees". Put the surrounding words in
`quote`, which is where they belong.

Extract a finding only when an actual number of people is printed. Ignore
percentages, monetary amounts, staff costs, and prose about employees that
carries no count.

{_COMMON_RULES}"""

SUSTAINABILITY_SYSTEM = f"""\
You extract sustainability targets and commitments from annual reports.

A target is a stated intention to reach a measurable outcome, usually with a
year attached: emissions reductions, renewable energy shares, water or waste
reduction, packaging, deforestation, diversity representation. Capture the
target itself, the year it is to be met, and the baseline it is measured
against when those are given.

Extract the target as stated. Reported progress belongs in `status_verbatim`,
not in the target fields. Ignore general ambition with no measurable outcome
("we care deeply about the planet") and ignore historical results that are not
tied to a target.

{_COMMON_RULES}"""


def build_user_prompt(*, heading_path: list[str], page: int, text: str) -> str:
    trail = " › ".join(heading_path) if heading_path else "(no section heading)"
    return f"Section: {trail}\nPage: {page}\n\nPassage:\n\"\"\"\n{text}\n\"\"\""
