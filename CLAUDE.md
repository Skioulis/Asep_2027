# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A static question-bank site for ASEP (Ανώτατο Συμβούλιο Επιλογής Προσωπικού — Greece's Supreme Civil Service Council) exam preparation, modeled after [skioulis.github.io/Asep-G-2025](https://skioulis.github.io/Asep-G-2025/). Users can browse all questions or take a random quiz, filtered by category.

## Current question data (2026 PDFs)

`data/` now holds the **2026 question bank**, extracted from ASEP's PDFs in the companion
Flask app (`~/PycharmProjects/ASEP-2027`, `data/`) and copied here unchanged. That
format adds `n` (question number in the PDF) per item and `source` per category,
which `app.js` ignores. To refresh, copy `data/index.json` + `data/categories/*.json`
from that project again.

**Do not run `main.py`**: it re-extracts the old 2025 `.docx` files in `questions/`
and would overwrite the 2026 questions. It and the docx description below are kept
for history.

## Running

```bash
# Serve the static site locally (fetch() needs http://, not file://)
python -m http.server 8137   # then open http://localhost:8137/

# (Old) extract the 2025 questions from .docx → overwrites data/ — don't
python main.py
```

## Key Files

- `main.py` — parses all `.docx` files in `questions/` and writes the question bank
- `questions/` — source `.docx` files, one per subject area (each file = one category)
- `data/index.json` — category manifest: `[{ name, slug, count }]`
- `data/categories/<slug>.json` — one compact question file per category (generated; do not edit manually)
- `index.html` + `app.js` — the static site (HTML + Bootstrap 5 + vanilla JS)

## Data Pipeline

`main.py` → `data/index.json` + `data/categories/*.json` → static site (`index.html` / `app.js`)

**Extraction logic (`main.py`)** — anchored on the red correct-answer, not rigid grouping:
- Category name is read from the `Γνωστικό Αντικείμενο: X` header inside each `.docx`
- The correct answer is the option whose text runs are red (FF0000, EE0000, C00000, DA0000 and similar variants)
- Blue paragraphs (002060 / 001F5F) are document headers — skipped
- **Question boundaries** are detected by bold, single-line, non-red paragraphs where that is reliable (`_bold_is_reliable` compares the bold-question count to the red-answer count); otherwise it falls back to grouping every 5 items
- `_expand_lines()` splits a paragraph into option lines on `\n` (breaks appear either in run text or as standalone `<w:br/>` runs)
- `_rebalance()` / `_split_block()` repair drift to the invariant "4 options / 1 red": deficient blocks (a bold *answer* mis-read as a question) are folded back; oversized blocks (a non-bold question swallowed as an option) are split apart
- Continuation fragments — a long answer wrapped onto a second paragraph, starting with a lowercase Greek letter but **not** an `α./β./γ./δ.` prefix — are merged back into the preceding option (`_is_continuation`)
- Blocks that still can't reach 4 options / 1 red are dropped and printed as warnings (currently 2: a Ρίτσος-poem question and one malformed "ελαστικότητα" formula question — both irregular in the source)

**Compact per-question schema** (`data/categories/<slug>.json`):
```json
{ "id": "dioikitiko-dikaio-1", "q": "…", "a": ["…","…","…","…"], "c": 3 }
```
`a` is the four options in order (index 0–3 = α/β/γ/δ); `c` is the 0-based index of the correct one. `app.js` expands this into `{ question, answers:[{option,text}], correctAnswer }` at load time.

## Categories (11 total, 1988 questions)

| Category | Questions |
|---|---|
| Οικονομικές Επιστήμες | 334 |
| Διοικητικό Δίκαιο | 303 |
| Συνταγματικό Δίκαιο | 265 |
| Πληροφορική και Ψηφιακή Διακυβέρνηση | 257 |
| Ευρωπαϊκοί Θεσμοί και Δίκαιο | 189 |
| Διοίκηση Ανθρώπινου Δυναμικού | 151 |
| Σύγχρονη Ιστορία της Ελλάδος | 144 |
| Κώδικας Κατάστασης Πολιτικών Διοικητικών Υπαλλήλων | 121 |
| Διοίκηση Επιχειρήσεων και Οργανισμών | 108 |
| Κώδικας συμπεριφοράς δημοσίων Υπαλλήλων | 86 |
| Γενικός Κανονισμός για την Προστασία των Δεδομένων (GDPR) | 30 |

## Frontend

`index.html` + `app.js` (Bootstrap 5 + vanilla JS). On load it fetches `index.json` (renders the category selector with counts) then all `categories/*.json` in parallel. Features:
- Category selector (filter by subject or "All")
- Random quiz mode (25 questions) with scoring and review
- Full browse mode (all questions, paginated, reveal-answer)
