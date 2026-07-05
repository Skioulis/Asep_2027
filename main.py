import json
import os
import re
import unicodedata
from docx import Document

# --- colour constants ---------------------------------------------------------
BLUE_COLORS = {'002060', '001F5F'}
RED_COLORS = {'FF0000', 'EE0000', 'C00000', 'DA0000', 'ED0000', 'CC0000',
              'B80000', '9F0000', 'FF0001', 'E00000', 'D00000', 'A50021',
              'C0504D', 'FF3333'}

# option prefixes such as "α. ", "β) ", "a. " …
OPTION_PREFIX = re.compile(r'^\s*[αβγδabcdΑΒΓΔABCD]\s*[.)]\s*')
# a continuation line starts with a lowercase Greek letter (the author wrapped
# a long answer onto a second paragraph, e.g. "διοικητικού οργάνου")
LOWERCASE_GREEK = re.compile(r'^[α-ωάέήίόύώϊϋΐΰ]')
STEM_END = (';', '?', ':')


def _is_continuation(text):
    """A wrapped-answer fragment: starts lowercase Greek but is not itself an
    α./β./γ./δ. option prefix."""
    return bool(LOWERCASE_GREEK.match(text)) and not OPTION_PREFIX.match(text)


# --- low level helpers --------------------------------------------------------
def _run_color(run):
    try:
        c = run.font.color.rgb if (run.font.color is not None
                                   and run.font.color.type is not None) else None
    except Exception:
        c = None
    return str(c) if c else None


def _para_is_blue(para):
    return any(_run_color(r) in BLUE_COLORS for r in para.runs)


def _para_is_bold(para):
    return any(r.bold for r in para.runs if r.text.strip())


def _expand_lines(para):
    """Split a paragraph into (text, is_red) lines.

    A single paragraph may hold several answer options separated by line
    breaks (``\\n``), which appear either inside a run's text or as a
    standalone ``<w:br/>`` run.  Splitting on ``\\n`` handles both.
    """
    cur, cur_red, lines = "", False, []
    for run in para.runs:
        run_red = _run_color(run) in RED_COLORS
        parts = run.text.split('\n')
        for i, part in enumerate(parts):
            cur += part
            if run_red and part.strip():
                cur_red = True
            if i < len(parts) - 1:
                if cur.strip():
                    lines.append((cur.strip(), cur_red))
                cur, cur_red = "", False
    if cur.strip():
        lines.append((cur.strip(), cur_red))
    return lines


def _clean(text):
    return OPTION_PREFIX.sub('', text).strip()


def _norm(text):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', text)).strip()


# --- category → slug ----------------------------------------------------------
_GREEK_MAP = {
    'α': 'a', 'β': 'v', 'γ': 'g', 'δ': 'd', 'ε': 'e', 'ζ': 'z', 'η': 'i',
    'θ': 'th', 'ι': 'i', 'κ': 'k', 'λ': 'l', 'μ': 'm', 'ν': 'n', 'ξ': 'x',
    'ο': 'o', 'π': 'p', 'ρ': 'r', 'σ': 's', 'ς': 's', 'τ': 't', 'υ': 'y',
    'φ': 'f', 'χ': 'ch', 'ψ': 'ps', 'ω': 'o',
    'ά': 'a', 'έ': 'e', 'ή': 'i', 'ί': 'i', 'ό': 'o', 'ύ': 'y', 'ώ': 'o',
    'ϊ': 'i', 'ϋ': 'y', 'ΐ': 'i', 'ΰ': 'y',
}


def _slugify(name):
    name = unicodedata.normalize('NFC', name).lower()
    out = []
    for ch in name:
        if ch in _GREEK_MAP:
            out.append(_GREEK_MAP[ch])
        elif ch.isascii() and ch.isalnum():
            out.append(ch)
        elif ch in ' -_':
            out.append('-')
        # everything else (punctuation, parentheses) is dropped
    slug = re.sub(r'-+', '-', ''.join(out)).strip('-')
    return slug or 'category'


# --- parsing ------------------------------------------------------------------
def _bold_is_reliable(doc):
    """True when bold single-line, non-red paragraphs line up with the number of
    red (correct) answers — i.e. bold reliably marks question boundaries."""
    header_done = False
    n_red = n_bold_q = 0
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        if not header_done:
            if text.startswith('Γνωστικό Αντικείμενο:'):
                header_done = True
            continue
        if _para_is_blue(para):
            continue
        lines = _expand_lines(para)
        any_red = any(red for _, red in lines)
        for _, red in lines:
            n_red += red
        if len(lines) == 1 and _para_is_bold(para) and not any_red:
            n_bold_q += 1
    if n_red == 0:
        return False
    return abs(n_red - n_bold_q) / n_red < 0.10


def _category_of(doc, fallback):
    for para in doc.paragraphs:
        if para.text.strip().startswith('Γνωστικό Αντικείμενο:'):
            return para.text.strip().removeprefix('Γνωστικό Αντικείμενο:').strip()
    return fallback


def _finalize_block(q_text, opts, category, warnings):
    """Repair an (question, options) block to exactly 4 options / 1 red.

    Continuation fragments (a long answer wrapped onto a second paragraph, which
    starts with a lowercase Greek letter) are merged back into the preceding
    option — but only when the block has more than 4 options, so legitimately
    lowercase 4-option questions are left untouched.
    """
    opts = list(opts)
    while len(opts) > 4:
        merge_idx = next(
            (i for i in range(1, len(opts))
             if _is_continuation(opts[i][0])),
            None,
        )
        if merge_idx is None:
            break
        prev_text, prev_red = opts[merge_idx - 1]
        frag_text, frag_red = opts[merge_idx]
        opts[merge_idx - 1] = (prev_text + ' ' + frag_text, prev_red or frag_red)
        del opts[merge_idx]

    red_idx = [i for i, (_, red) in enumerate(opts) if red]
    if len(opts) != 4 or len(red_idx) != 1:
        warnings.append(
            f"[{category}] {len(opts)} opts / {len(red_idx)} red :: {q_text[:70]}")
        return None

    return {
        "question": _norm(q_text),
        "answers": [_norm(_clean(opts[k][0])) for k in range(4)],
        "correctAnswer": red_idx[0],
    }


def _split_block(q_text, opts):
    """Turn one raw block into one-or-more (q, [4 opts]) blocks.

    Options are consumed four at a time; a lowercase-Greek continuation line is
    merged into the option before it.  Once four options are gathered the next
    line is treated as the following question (this recovers questions that were
    not bold and therefore got swallowed as an option)."""
    result = []
    cur_q = q_text
    buf = []
    i = 0
    while i < len(opts):
        text, red = opts[i]
        i += 1
        if buf and _is_continuation(text):
            pt, pr = buf[-1]
            buf[-1] = (pt + ' ' + text, pr or red)
            continue
        buf.append((text, red))
        if len(buf) == 4:
            result.append((cur_q, buf))
            buf = []
            if i < len(opts):
                cur_q = opts[i][0]
                i += 1
    if buf:
        result.append((cur_q, buf))
    return result


def _rebalance(blocks):
    """Fix blocks whose option count drifted from four.

    * deficient blocks (<4 options) — the question was actually a bold *answer*
      option, so fold it back into the preceding block;
    * oversized blocks (>4 options) — a question was not bold and got swallowed,
      so split them apart."""
    merged = []
    for q_text, opts in blocks:
        if len(opts) < 4 and merged:
            prev_q, prev_opts = merged[-1]
            prev_opts.append((q_text, False))
            prev_opts.extend(opts)
        else:
            merged.append((q_text, list(opts)))

    out = []
    for q_text, opts in merged:
        if len(opts) == 4:
            out.append((q_text, opts))
        else:
            out.extend(_split_block(q_text, opts))
    return out


def _parse_bold(doc, category, warnings):
    """Segment questions on bold single-line paragraphs."""
    header_done = False
    blocks = []          # list of (q_text, [(opt_text, red), ...])
    cur = None
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        if not header_done:
            if text.startswith('Γνωστικό Αντικείμενο:'):
                header_done = True
            continue
        if _para_is_blue(para):
            continue
        lines = _expand_lines(para)
        any_red = any(red for _, red in lines)
        is_question = (len(lines) == 1 and _para_is_bold(para) and not any_red
                       and not OPTION_PREFIX.match(text))
        if is_question:
            cur = (text, [])
            blocks.append(cur)
        else:
            if cur is None:
                continue
            cur[1].extend(lines)

    questions = []
    for q_text, opts in _rebalance(blocks):
        q = _finalize_block(q_text, opts, category, warnings)
        if q:
            questions.append(q)
    return questions


def _parse_group_of_five(doc, category, warnings):
    """Legacy fallback for files where bold does not mark questions.

    Flattens all answer lines and groups them in blocks of five
    (question + four options); a continuation fragment would break this, but
    such files have none.
    """
    header_done = False
    items = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        if not header_done:
            if text.startswith('Γνωστικό Αντικείμενο:'):
                header_done = True
            continue
        if _para_is_blue(para):
            continue
        items.extend(_expand_lines(para))

    questions = []
    i = 0
    while i + 4 < len(items):
        q_text, q_red = items[i]
        opts = items[i + 1:i + 5]
        if q_red or sum(1 for _, red in opts if red) != 1:
            i += 1
            continue
        q = _finalize_block(q_text, opts, category, warnings)
        if q:
            questions.append(q)
        i += 5
    return questions


def extract_from_file(filepath, warnings):
    doc = Document(filepath)
    category = _category_of(doc, os.path.splitext(os.path.basename(filepath))[0])
    if _bold_is_reliable(doc):
        questions = _parse_bold(doc, category, warnings)
    else:
        questions = _parse_group_of_five(doc, category, warnings)
    return category, questions


# --- output -------------------------------------------------------------------
def main():
    questions_dir = "questions"
    data_dir = "data"
    cat_dir = os.path.join(data_dir, "categories")
    os.makedirs(cat_dir, exist_ok=True)

    index = []
    warnings = []
    total = 0

    for filename in sorted(os.listdir(questions_dir)):
        if not filename.endswith(".docx") or filename.startswith("26."):
            continue
        filepath = os.path.join(questions_dir, filename)
        category, questions = extract_from_file(filepath, warnings)
        slug = _slugify(category)

        payload = [
            {
                "id": f"{slug}-{n + 1}",
                "q": q["question"],
                "a": q["answers"],
                "c": q["correctAnswer"],
            }
            for n, q in enumerate(questions)
        ]
        out_path = os.path.join(cat_dir, f"{slug}.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(',', ':'))

        index.append({"name": category, "slug": slug, "count": len(questions)})
        total += len(questions)
        print(f"{filename}\n  → {category} [{slug}]: {len(questions)} questions")

    with open(os.path.join(data_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, separators=(',', ':'))

    print(f"\nTotal: {total} questions across {len(index)} categories")
    if warnings:
        print(f"\n{len(warnings)} block(s) needed review:")
        for w in warnings:
            print("  " + w)


if __name__ == "__main__":
    main()
