BROCHURE VALIDATION - INSTALLATION

Purpose
-------
This adds a separate validation script without changing the current agent
architecture or replacing kb.py, tools.py, agent.py, or ui.py.

Files
-----
validate_brochure.py
    Runs extraction, chunking, embedding/index, and retrieval smoke checks.

mana_dale_questions.json
    Optional example of property-specific evidence checks for Mana Dale.
    Make a separate JSON file for each new brochure/property.

How to install
--------------
1. Extract these files into C:\lead_agent.
2. Do NOT replace kb.py or any existing project files.

Run general validation
----------------------
    python validate_brochure.py

Run against another PDF
-----------------------
    python validate_brochure.py --brochure "C:\path\to\new_brochure.pdf"

Run with property-specific expected facts
-----------------------------------------
    python validate_brochure.py --questions mana_dale_questions.json

For a new property, copy mana_dale_questions.json, rename it, and update the
questions and expected_any values to facts confirmed in that property's PDF.

JSON format
-----------
[
  {
    "question": "How many homes are in the project?",
    "expected_any": ["680 units", "680 homes"]
  }
]

A case passes when at least one expected phrase occurs in the retrieved top-k
chunk text. This is an evidence-presence check, not a complete factual-answer
or semantic correctness evaluation. Check the retrieved evidence manually
when a case fails or when the brochure contains OCR/noisy text.

What the generic checks mean
----------------------------
The generic questions test whether the retrieval pipeline returns non-empty,
usable chunks. They do NOT require every brochure to contain every category,
and they do NOT prove that the retrieved chunks answer the questions.

Architecture
------------
The script imports and calls the existing:
    kb.extract_text()
    kb.chunk_fixed()
    kb.KnowledgeBase.build()
    index.search()

No changes to the live agent are needed. The UI continues to use its current
knowledge-base loading flow.
