# Vendored from the bamba repository: tool/reader_text/bamba_words.py, with
# fold_table.json from test/fixtures/reader_text/fold_table.json.
# Keep this file byte-identical to the source except this header and the
# _FOLD_PATH line (the fold table sits beside this file here). Update it by
# copying the source again; backend/tests/test_reader_text_vectors.py checks it
# against the shared vectors.
# ruff: noqa: E741  (the source uses `l` for a line; kept identical to it)
"""Reference implementation of Bamba's reader-supplied text rules.

Normative description: `reader-text-spec.md` ("bamba-words-v1").
The Flutter app (Dart) and Bamba Guide Studio (Python) must produce identical
results; `test/fixtures/reader_text/vectors.json` pins them. This module is
deliberately dependency-free so Studio can vendor it unchanged.

Three audiences use it:

* Studio builds the `readerText` block of a guide from the poem it holds
  (`build_reader_text`) and checks that no reader-facing text quotes the poem
  (`scan_for_quotes`).
* The app matches what a student pasted, typed or scanned (`match_reader_text`)
  and turns it into the guide's lines (part of the match result).
* Tests use both to prove the round trip.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ALGORITHM = "bamba-words-v1"
MIN_HINT_WORDS = 4
HINT_HEX_CHARS = 4  # 16 bits
MIN_POEM_WORDS = 20

_FOLD_PATH = Path(__file__).resolve().parent / "fold_table.json"  # Studio: vendored beside this file
FOLD: dict[str, str] = json.loads(_FOLD_PATH.read_text(encoding="utf-8"))

APOSTROPHES = set("'’‘ʼ′`´")
JOINING_HYPHENS = set("-‐‑")
DELETED = set("­​‌‍⁠﻿")  # soft hyphen, zero-width


def _is_mark(ch: str) -> bool:
    return "̀" <= ch <= "ͯ"


# --------------------------------------------------------------------------
# Tokens
# --------------------------------------------------------------------------


@dataclass
class Token:
    norm: str  # normalised form used for hashing
    kind: str  # "word" or "number"
    start: int  # offset of first character in the original text
    end: int  # offset after the last character
    line: int  # 0-based index of the original line the token starts on
    display: str  # original characters, minus any hyphenated line break


def _prepare(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def tokenize(text: str) -> list[Token]:
    """Split text into normalised tokens, keeping their original positions.

    Rules (bamba-words-v1):
    1. Lowercase, then fold accented Latin letters and ligatures (fold table).
    2. Delete combining marks, soft hyphens and zero-width characters.
    3. Apostrophes never break a word and are dropped (o'er -> oer).
    4. A hyphen between two letters or digits joins them (self-same -> selfsame).
       A hyphen at the end of a line followed by a lowercase letter on the
       next line joins across the break (PDF/print hyphenation).
    5. '&' is the word 'and'.
    6. Letters and digits form tokens; everything else separates them.
    7. A token made only of digits is a "number": numbers are ignored when
       hashing and counting, so margin line numbers and page numbers vanish.
    """
    text = _prepare(text)
    tokens: list[Token] = []
    n = len(text)
    i = 0
    line = 0
    cur: list[str] = []
    disp: list[str] = []
    start = -1
    start_line = 0
    last_end = -1

    def flush() -> None:
        nonlocal cur, disp, start
        if cur:
            norm = "".join(cur)
            kind = "number" if norm.isdecimal() else "word"
            tokens.append(Token(norm, kind, start, last_end, start_line, "".join(disp)))
        cur, disp, start = [], [], -1

    def is_wordchar(c: str) -> bool:
        return c.isalpha() or c.isdecimal() or _is_mark(c)

    while i < n:
        ch = text[i]
        if ch in DELETED or _is_mark(ch):
            if cur:
                disp.append(ch if ch not in DELETED else "")
                last_end = i + 1
            i += 1
            continue
        if ch in APOSTROPHES:
            if cur:
                disp.append(ch)
                last_end = i + 1
            i += 1
            continue
        if ch in JOINING_HYPHENS and cur:
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt and is_wordchar(nxt):
                disp.append(ch)
                last_end = i + 1
                i += 1
                continue
            # line-end hyphenation: "-", optional spaces, newline, spaces, lowercase
            j = i + 1
            while j < n and text[j] in " \t":
                j += 1
            if j < n and text[j] == "\n":
                k = j + 1
                while k < n and text[k] in " \t":
                    k += 1
                if k < n and text[k].isalpha() and text[k].lower() == text[k] and text[k].upper() != text[k]:
                    line += 1
                    i = k
                    continue
            flush()
            i += 1
            continue
        if ch == "&":
            flush()
            tokens.append(Token("and", "word", i, i + 1, line, "&"))
            i += 1
            continue
        if ch.isalpha() or ch.isdecimal():
            lowered = ch.lower()
            out = "".join(FOLD.get(c, c) for c in lowered if not _is_mark(c))
            if not cur:
                start = i
                start_line = line
            cur.append(out)
            disp.append(ch)
            last_end = i + 1
            i += 1
            continue
        flush()
        if ch == "\n":
            line += 1
        i += 1
    flush()
    return tokens


def words_of(text: str) -> list[str]:
    return [t.norm for t in tokenize(text) if t.kind == "word"]


def text_hash(words: list[str]) -> str:
    return hashlib.sha256(" ".join(words).encode("utf-8")).hexdigest()


def hint_for(poem_id: str, words: list[str]) -> str:
    """16-bit check of a group of lines, salted with the poem id.

    It does not include the group's position, so a window of the student's
    words needs hashing only once per distinct group size; identical refrain
    lines share a hint and the in-order chain tells them apart.
    """
    payload = f"bamba-hint-v1\n{poem_id}\n{' '.join(words)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:HINT_HEX_CHARS]


# --------------------------------------------------------------------------
# Studio side: build the readerText block from the canonical poem
# --------------------------------------------------------------------------


@dataclass
class LineSpec:
    id: str
    text: str  # Studio only: never exported for a reader-text guide


def line_word_lists(lines: list[str]) -> list[list[str]]:
    """Words per line, tokenising the poem as one stream.

    A token belongs to the line on which it starts, so a word hyphenated
    across a line break counts once, on its first line.
    """
    joined = "\n".join(lines)
    out: list[list[str]] = [[] for _ in lines]
    for t in tokenize(joined):
        if t.kind == "word":
            out[t.line].append(t.norm)
    return out


def edge_numbers(line: str) -> str | None:
    toks = tokenize(line)
    if not toks:
        return None
    lead = toks[0].kind == "number"
    trail = toks[-1].kind == "number" and len(toks) > 1
    if lead and trail:
        return "both"
    if lead:
        return "start"
    if trail:
        return "end"
    return None


def hint_groups(word_counts: list[int]) -> list[list[int]]:
    """Group consecutive lines until each group holds MIN_HINT_WORDS words."""
    groups: list[list[int]] = []
    current: list[int] = []
    total = 0
    for index, count in enumerate(word_counts):
        current.append(index)
        total += count
        if total >= MIN_HINT_WORDS:
            groups.append(current)
            current, total = [], 0
    if current:
        if groups:
            groups[-1].extend(current)
        else:
            groups.append(current)
    return groups


class ReaderTextError(ValueError):
    pass


def build_reader_text(poem_id: str, lines: list[LineSpec]) -> dict:
    """Return {"readerText": {...}, "lines": {lineId: {...}}} for export."""
    texts = [line.text for line in lines]
    per_line = line_word_lists(texts)
    problems = [lines[i].id for i, words in enumerate(per_line) if not words]
    if problems:
        raise ReaderTextError(
            "Every line needs at least one word; make these stanza titles or "
            "merge them: " + ", ".join(problems)
        )
    all_words = [w for words in per_line for w in words]
    if len(all_words) < MIN_POEM_WORDS:
        raise ReaderTextError(f"Poems need at least {MIN_POEM_WORDS} words for reader text.")
    counts = [len(words) for words in per_line]
    hints = []
    for group in hint_groups(counts):
        words = [w for i in group for w in per_line[i]]
        hints.append({"lineIds": [lines[i].id for i in group], "hint": hint_for(poem_id, words)})
    line_meta = {}
    for i, line in enumerate(lines):
        meta = {"wordCount": counts[i]}
        edge = edge_numbers(line.text)
        if edge:
            meta["edgeNumbers"] = edge
        line_meta[line.id] = meta
    return {
        "readerText": {
            "algorithm": ALGORITHM,
            "wordCount": len(all_words),
            "sha256": text_hash(all_words),
            "hints": hints,
        },
        "lines": line_meta,
    }


# --------------------------------------------------------------------------
# App side: match what the student supplied
# --------------------------------------------------------------------------


@dataclass
class GuideShape:
    """What a reader-text guide exports: no words, only shape and hashes."""

    poem_id: str
    line_ids: list[str]
    word_counts: list[int]
    edge: list[str | None]
    word_count: int
    sha256: str
    hints: list[tuple[list[int], str]]  # (line indices, hint)

    @classmethod
    def from_guide(cls, plan: dict) -> "GuideShape":
        rt = plan["poem"]["readerText"]
        lines = sorted(plan["lines"], key=lambda l: l["orderIndex"])
        index = {l["id"]: i for i, l in enumerate(lines)}
        return cls(
            poem_id=plan["poem"]["id"],
            line_ids=[l["id"] for l in lines],
            word_counts=[l["wordCount"] for l in lines],
            edge=[l.get("edgeNumbers") for l in lines],
            word_count=rt["wordCount"],
            sha256=rt["sha256"],
            hints=[([index[i] for i in h["lineIds"]], h["hint"]) for h in rt["hints"]],
        )


@dataclass
class Issue:
    """Something the student can fix, located in their own text."""

    kind: str  # different | order | missing | ends_early
    lines: list[int]  # 0-based guide line indices
    start: int  # character offsets into the student's text
    end: int
    text: str  # the student's characters there ('' for missing lines)


@dataclass
class MatchResult:
    status: str  # matched | mismatch | different_poem | empty
    lines: list[str] = field(default_factory=list)  # display text per guide line
    issues: list[Issue] = field(default_factory=list)
    matched_fraction: float = 0.0
    method: str = ""  # window | aligned | repaired
    ignored_lines: list[int] = field(default_factory=list)  # student's lines skipped inside the poem

    @property
    def differing_lines(self) -> list[int]:
        return sorted({line for issue in self.issues for line in issue.lines})


def _window_search(words: list[Token], shape: GuideShape) -> int | None:
    n = shape.word_count
    norms = [t.norm for t in words]
    for i in range(0, len(norms) - n + 1):
        if text_hash(norms[i : i + n]) == shape.sha256:
            return i
    return None


def _group_sizes(shape: GuideShape) -> list[int]:
    return [sum(shape.word_counts[i] for i in lines) for lines, _ in shape.hints]


def _candidates(norms: list[str], shape: GuideShape, sizes: list[int]) -> list[list[int]]:
    """Positions where each group's hint matches the student's words."""
    by_size: dict[int, dict[str, list[int]]] = {}
    for k in set(sizes):
        table: dict[str, list[int]] = {}
        for p in range(0, len(norms) - k + 1):
            table.setdefault(hint_for(shape.poem_id, norms[p : p + k]), []).append(p)
        by_size[k] = table
    return [by_size[sizes[g]].get(hint, []) for g, (_, hint) in enumerate(shape.hints)]


def _chain(candidates: list[list[int]], sizes: list[int]) -> dict[int, int]:
    """Longest chain of (group, position) increasing in both, without overlap.

    Ties prefer the chain whose positions deviate least from the guide's
    spacing, so a swapped pair keeps the copy that sits where it belongs.
    """
    best: dict[tuple[int, int], tuple[int, int, tuple[int, int] | None]] = {}
    for g, ps in enumerate(candidates):
        for p in ps:
            score, dev, prev = 1, 0, None
            for (pg, pp), (pscore, pdev, _) in best.items():
                if pg < g and pp + sizes[pg] <= p:
                    extra = abs(p - (pp + sum(sizes[pg:g])))
                    if pscore + 1 > score or (pscore + 1 == score and pdev + extra < dev):
                        score, dev, prev = pscore + 1, pdev + extra, (pg, pp)
            best[(g, p)] = (score, dev, prev)
    if not best:
        return {}
    node = max(best, key=lambda n: (best[n][0], -best[n][1]))
    chain: dict[int, int] = {}
    while node is not None:
        chain[node[0]] = node[1]
        node = best[node][2]
    return chain


MAX_REPAIR_UNITS = 3
MAX_REPAIR_CANDIDATES = 16
MAX_EDGE_JUNK_CHARS = 3


def _line_bounds(words: list[Token], i: int) -> tuple[bool, bool]:
    first = i == 0 or words[i - 1].line < words[i].line
    last = i == len(words) - 1 or words[i + 1].line > words[i].line
    return first, last


def _edge_junk(words: list[Token], i: int) -> bool:
    """A short token at the start or end of a student's line.

    Scanned margin line numbers come back as almost anything ("15" -> "Is",
    "45" -> "&", "60" -> "GY"). Such a token may be set aside, but only if
    the poem then hashes exactly, so a real word can never be lost.
    """
    first, last = _line_bounds(words, i)
    return (first != last) and len(words[i].display) <= MAX_EDGE_JUNK_CHARS


def _ignorable(words: list[Token], selected: set[int], i: int) -> bool:
    """May this unselected word, lying inside the poem, be left out?

    Only page furniture: a whole line that holds no poem words (page header,
    page number, section numeral, footnote), or a misread margin number at
    the start or end of a line. The full-poem hash still decides.
    """
    line = words[i].line
    if not any(words[j].line == line for j in selected):
        return True
    return _edge_junk(words, i)


def _repair(words: list[Token], shape: GuideShape, sizes: list[int], placed: dict[int, list[int]],
            run: list[int]) -> dict[int, list[int]] | None:
    """Fit a run of unmatched groups by setting aside up to three pieces of
    page furniture: whole lines, or short tokens at a line's start or end."""
    from itertools import combinations

    before = run[0] - 1 if run[0] - 1 in placed else None
    after = run[-1] + 1 if run[-1] + 1 in placed else None
    lo = placed[before][-1] + 1 if before is not None else 0
    hi = placed[after][0] if after is not None else len(words)
    if lo > hi:
        return None
    units: list[frozenset[int]] = []
    for ln in sorted({words[i].line for i in range(lo, hi)}):
        members = [i for i in range(lo, hi) if words[i].line == ln]
        whole = (members[0] == 0 or words[members[0] - 1].line < ln) and \
                (members[-1] == len(words) - 1 or words[members[-1] + 1].line > ln)
        if whole:
            units.append(frozenset(members))
    ends = [i for i in range(lo, hi) if _edge_junk(words, i) and _line_bounds(words, i)[1]]
    starts = [i for i in range(lo, hi) if _edge_junk(words, i) and _line_bounds(words, i)[0]]
    units += [frozenset({i}) for i in ends + starts]
    if len(units) > MAX_REPAIR_CANDIDATES:
        units = units[:MAX_REPAIR_CANDIDATES]
    norms = [t.norm for t in words]
    for r in range(0, MAX_REPAIR_UNITS + 1):
        for drop in combinations(units, r):
            dropped = set().union(*drop) if drop else set()
            remaining = [i for i in range(lo, hi) if i not in dropped]
            offsets = [0]
            if before is None:
                offsets = [k for k in range(len(remaining))
                           if k == 0 or words[remaining[k - 1]].line < words[remaining[k]].line]
            for o in offsets:
                fit: dict[int, list[int]] = {}
                for g in run:
                    idx = remaining[o : o + sizes[g]]
                    if len(idx) < sizes[g] or hint_for(shape.poem_id, [norms[i] for i in idx]) != shape.hints[g][1]:
                        break
                    fit[g] = idx
                    o += sizes[g]
                else:
                    if after is None or o == len(remaining):
                        return fit
    return None


def _accept(words: list[Token], shape: GuideShape, placed: dict[int, list[int]]) -> list[int] | None:
    """Return the selected word indices if they are exactly the poem."""
    selected = [i for g in range(len(shape.hints)) for i in placed[g]]
    if any(b <= a for a, b in zip(selected, selected[1:])):
        return None
    chosen = set(selected)
    if not all(_ignorable(words, chosen, i) for i in range(selected[0], selected[-1] + 1) if i not in chosen):
        return None
    if text_hash([words[i].norm for i in selected]) != shape.sha256:
        return None
    return selected


def match_reader_text(text: str, shape: GuideShape) -> MatchResult:
    tokens = tokenize(text)
    words = [t for t in tokens if t.kind == "word"]
    if not words:
        return MatchResult("empty")

    start = _window_search(words, shape)
    if start is not None:
        selected = list(range(start, start + shape.word_count))
        return MatchResult("matched", _display_lines(text, tokens, words, selected, shape),
                           matched_fraction=1.0, method="window")

    sizes = _group_sizes(shape)
    norms = [t.norm for t in words]
    candidates = _candidates(norms, shape, sizes)
    chain = _chain(candidates, sizes)
    placed: dict[int, list[int]] = {g: list(range(p, p + sizes[g])) for g, p in chain.items()}
    repaired = False
    for run in _runs([g for g in range(len(shape.hints)) if g not in placed]):
        fit = _repair(words, shape, sizes, placed, run)
        if fit:
            placed.update(fit)
            repaired = True

    total = len(shape.hints)
    if len(placed) == total:
        selected = _accept(words, shape, placed)
        if selected is not None:
            chosen = set(selected)
            ignored = sorted({words[i].line for i in range(selected[0], selected[-1] + 1) if i not in chosen})
            return MatchResult("matched", _display_lines(text, tokens, words, selected, shape), matched_fraction=1.0,
                               method="repaired" if repaired or ignored else "aligned", ignored_lines=ignored)

    fraction = len(placed) / total
    contiguous_pair = any(g + 1 in placed and placed[g][-1] + 1 == placed[g + 1][0] for g in placed)
    if fraction < 0.3 and not contiguous_pair:
        return MatchResult("different_poem", matched_fraction=fraction)
    return MatchResult("mismatch", issues=_diagnose(text, words, shape, sizes, placed, candidates),
                       matched_fraction=fraction)


def _runs(groups: list[int]) -> list[list[int]]:
    runs: list[list[int]] = []
    for g in groups:
        if runs and g == runs[-1][-1] + 1:
            runs[-1].append(g)
        else:
            runs.append([g])
    return runs


def _diagnose(text: str, words: list[Token], shape: GuideShape, sizes: list[int],
              placed: dict[int, list[int]], candidates: list[list[int]]) -> list[Issue]:
    text = _prepare(text)
    total = len(shape.hints)
    issues: list[Issue] = []

    def span_text(lo: int, hi: int) -> tuple[int, int, str]:
        if lo >= hi:
            at = words[lo - 1].end if 0 < lo <= len(words) else (words[0].start if words else 0)
            return at, at, ""
        a, b = words[lo].start, words[hi - 1].end
        return a, b, text[a:b]

    def lines_of(groups) -> list[int]:
        return [line for g in groups for line in shape.hints[g][0]]

    for run in _runs([g for g in range(total) if g not in placed]):
        before = run[0] - 1 if run[0] - 1 in placed else None
        after = run[-1] + 1 if run[-1] + 1 in placed else None
        run_words = sum(sizes[g] for g in run)
        lo = placed[before][-1] + 1 if before is not None else max(0, (placed[after][0] if after is not None else 0) - run_words)
        hi = placed[after][0] if after is not None else min(len(words), lo + run_words)
        groups = list(run)
        kind = "different"
        # A neighbour that sits away from where the guide expects it is part
        # of the problem (a swapped or duplicated line), so show it too.
        if before is not None and before - 1 in placed and placed[before][0] != placed[before - 1][-1] + 1:
            groups.insert(0, before)
            lo = min(lo, placed[before - 1][-1] + 1)
        if any(candidates[g] for g in run):
            kind = "order"
            if after is not None:
                if placed[after][0] != lo + run_words:
                    groups.append(after)
                    hi = max(hi, placed[after][-1] + 1)
                    nxt = after + 1
                    if nxt in placed:
                        hi = max(hi, placed[nxt][0])
        elif after is None and lo >= len(words):
            kind = "ends_early"
        elif lo >= hi:
            kind = "missing"
        a, b, s = span_text(lo, hi)
        issues.append(Issue(kind, lines_of(sorted(set(groups))), a, b, s))

    # Extra words inside the poem, between two groups that both matched.
    chosen = {i for idx in placed.values() for i in idx}
    for g in range(total - 1):
        if g in placed and g + 1 in placed:
            lo, hi = placed[g][-1] + 1, placed[g + 1][0]
            if lo < hi and not all(_ignorable(words, chosen, i) for i in range(lo, hi)):
                last_line = shape.word_counts[shape.hints[g][0][-1]]
                first_line = shape.word_counts[shape.hints[g + 1][0][0]]
                a = words[placed[g][-last_line]].start
                b = words[placed[g + 1][first_line - 1]].end
                issues.append(Issue("different", lines_of([g])[-1:] + lines_of([g + 1])[:1], a, b, text[a:b]))
    issues.sort(key=lambda issue: issue.start)
    return issues


def _display_lines(text: str, tokens: list[Token], words: list[Token], selected: list[int],
                   shape: GuideShape) -> list[str]:
    """Rebuild each guide line from the student's own characters.

    Punctuation touching a line's first and last words is kept; furniture
    words set aside inside a line are dropped; line breaks inside a guide line
    become spaces.
    """
    text = _prepare(text)
    index_of = {id(t): i for i, t in enumerate(tokens)}
    chosen_tokens = {index_of[id(words[i])] for i in selected}
    out = []
    q = 0
    for line_index, count in enumerate(shape.word_counts):
        idx = selected[q : q + count]
        q += count
        ti, tj = index_of[id(words[idx[0]])], index_of[id(words[idx[-1]])]
        edge = shape.edge[line_index]
        if edge in ("start", "both") and ti > 0 and tokens[ti - 1].kind == "number":
            ti -= 1
        if edge in ("end", "both") and tj + 1 < len(tokens) and tokens[tj + 1].kind == "number":
            tj += 1
        def interior_number(k: int) -> bool:
            # a numeral inside the line; a number ending or starting one of
            # the student's own lines is a margin number and is dropped
            t = tokens[k]
            ends = k + 1 >= len(tokens) or tokens[k + 1].line > t.line
            begins = k == 0 or tokens[k - 1].line < t.line
            return t.kind == "number" and (k in (ti, tj) or not (ends or begins))

        keep = {k for k in range(ti, tj + 1) if k in chosen_tokens or interior_number(k)}
        # Punctuation before the first word and after the last belongs to
        # this line ("— and", "for Death –"), unless it touches a word of the
        # neighbouring line, which happens when the student's line breaks
        # were lost.
        start = tokens[ti].start
        prev_end = tokens[ti - 1].end if ti > 0 else 0
        newline = text.rfind("\n", prev_end, start)
        if newline >= 0 or ti == 0:
            left = newline + 1 if newline >= 0 else 0
            first_chunk = re.search(r"\S", text[left:start])
            if first_chunk:
                start = left + first_chunk.start()
        else:  # same student line as the previous word: only attached marks
            while start > prev_end and not text[start - 1].isspace():
                start -= 1
        end = tokens[tj].end
        next_start = tokens[tj + 1].start if tj + 1 < len(tokens) else len(text)
        newline = text.find("\n", end)
        right = min(next_start, newline if newline >= 0 else len(text))
        base = end
        for m in re.finditer(r"\S+", text[base:right]):
            touches_next = base + m.end() == next_start and tj + 1 < len(tokens)
            if not touches_next:
                end = base + m.end()
        parts = []
        cursor = start
        for k in range(ti, tj + 1):
            t = tokens[k]
            if k in keep:
                parts.append(text[cursor : t.start])
                parts.append(t.display)
            cursor = t.end
        parts.append(text[cursor:end])
        line = "".join(parts)
        line = re.sub(r"[ \t]*\n[ \t]*", " ", line).strip()
        out.append(line)
    return out


# --------------------------------------------------------------------------
# Studio side: copyright scan of reader-facing text
# --------------------------------------------------------------------------

PLACEHOLDER = re.compile(r"\{\{\s*(poem|line:[^}]+|lines:[^}]+|words:[^}]+)\s*\}\}")
PLACEHOLDER_PARTS = re.compile(r"\{\{\s*(?:(poem)|line:([^}\s]+)|lines:([^}\s]+)\.\.([^}\s]+)|words:([^}\s:]+):(\d+)(?:-(\d+))?)\s*\}\}")


@dataclass
class QuoteFinding:
    field: str
    words: list[str]
    severity: str  # blocking | warning


BLOCK_AT_WORDS = 4  # calibrated: 0 false positives across 240 guide/poem pairs


_INNER_HYPHEN = re.compile(r"(?<=\w)[-\u2010\u2011](?=\w)")


def scan_for_quotes(poem_text: str, fields: dict[str, str], *, block_at: int = BLOCK_AT_WORDS,
                    warn_at: int | None = None, exempt_phrases: list[str] | None = None) -> list[QuoteFinding]:
    """Find runs of consecutive poem words in reader-facing text.

    A run of `block_at` or more consecutive words that also appear
    consecutively in the poem blocks export (`warn_at`, if lower, warns).
    Placeholders are removed first: they render the student's own text.
    Matching uses bamba-words normalisation, so quote marks, capitals,
    punctuation and dashes make no difference; it runs twice, with
    hyphenated words joined and split, so "well loved" still finds
    "well-loved".
    """
    found: list[QuoteFinding] = []
    for split in (False, True):
        prep = (lambda t: _INNER_HYPHEN.sub(" ", t)) if split else (lambda t: t)
        found += _scan(prep(poem_text), {k: prep(v or "") for k, v in fields.items()}, block_at,
                       warn_at or block_at, [prep(p) for p in (exempt_phrases or [])])
    # The two passes find the same quotation twice; keep the longer of any
    # two findings in a field whose letters overlap.
    found.sort(key=lambda f: -len("".join(f.words)))
    kept: list[QuoteFinding] = []
    for f in found:
        letters = "".join(f.words)
        if not any(k.field == f.field and letters in "".join(k.words) for k in kept):
            kept.append(f)
    return kept


def _scan(poem_text: str, fields: dict[str, str], block_at: int, warn_at: int,
          exempt_phrases: list[str]) -> list[QuoteFinding]:
    poem = words_of(poem_text)
    ngrams = {tuple(poem[i : i + warn_at]) for i in range(len(poem) - warn_at + 1)}
    exempt = {tuple(words_of(p)) for p in exempt_phrases}
    findings: list[QuoteFinding] = []
    for name, value in fields.items():
        if not value:
            continue
        words = words_of(PLACEHOLDER.sub(" \u2063 ", value).replace("\u2063", "."))
        i = 0
        while i <= len(words) - warn_at:
            if tuple(words[i : i + warn_at]) in ngrams:
                j = i + warn_at
                while j < len(words) and _extends(poem, words[i : j + 1]):
                    j += 1
                run = words[i:j]
                if tuple(run) not in exempt:
                    findings.append(QuoteFinding(name, run, "blocking" if len(run) >= block_at else "warning"))
                i = j
            else:
                i += 1
    return findings


def _extends(poem: list[str], run: list[str]) -> bool:
    k = len(run)
    return any(poem[i : i + k] == run for i in range(len(poem) - k + 1))


# --------------------------------------------------------------------------
# Placeholders: quoting the student's own text
# --------------------------------------------------------------------------


def render_placeholders(text: str, line_ids: list[str], display_lines: list[str],
                        stanza_breaks_after: set[int] | None = None) -> str:
    """Fill {{poem}}, {{line:ID}}, {{lines:A..B}} and {{words:ID:3-5}}.

    Reference behaviour for the app. Words are counted as bamba-words tokens
    of the line (numbers excluded), 1-based, and rendered from the student's
    characters without the punctuation around them.
    """
    index = {lid: i for i, lid in enumerate(line_ids)}
    breaks = stanza_breaks_after or set()

    def poem() -> str:
        out = []
        for i, line in enumerate(display_lines):
            out.append(line)
            if i in breaks and i + 1 < len(display_lines):
                out.append("")
        return "\n".join(out)

    def words(lid: str, a: int, b: int) -> str:
        line = display_lines[index[lid]]
        toks = [t for t in tokenize(line) if t.kind == "word"]
        return line[toks[a - 1].start : toks[b - 1].end]

    def sub(m: re.Match) -> str:
        whole, line, a_id, b_id, w_id, w_a, w_b = m.groups()
        if whole:
            return poem()
        if line:
            return display_lines[index[line]]
        if a_id:
            return "\n".join(display_lines[index[a_id] : index[b_id] + 1])
        return words(w_id, int(w_a), int(w_b or w_a))

    return PLACEHOLDER_PARTS.sub(sub, text)


# --------------------------------------------------------------------------
# Studio: every check a reader-text guide must pass before export
# --------------------------------------------------------------------------

READER_FACING = {
    "guide": ("title", "description"),
    "session": ("title", "subtitle", "focusSummary"),
    "page": ("title", "bodyMarkdown", "prompt"),
    "chunk": ("label",),
    "stanza": ("title",),
}


def reader_facing_fields(plan: dict) -> dict[str, str]:
    """Every string a reader can see, keyed by a readable location."""
    fields: dict[str, str] = {}
    for key in READER_FACING["guide"]:
        fields[f"guide.{key}"] = plan["guide"].get(key) or ""
    cover = plan["poem"].get("coverImage") or {}
    fields["poem.coverImage.alt"] = cover.get("alt") or ""
    for st in plan.get("stanzas", []):
        fields[f"stanza[{st['id']}].title"] = st.get("title") or ""
    for c in plan.get("chunks", []):
        fields[f"chunk[{c['id']}].label"] = c.get("label") or ""
    for session in plan.get("sessions", []):
        for key in READER_FACING["session"]:
            fields[f"session[{session['id']}].{key}"] = session.get(key) or ""
        for page in session.get("pages", []):
            for key in READER_FACING["page"]:
                fields[f"page[{page['id']}].{key}"] = page.get(key) or ""
    # Metadata is not shown today, but it ships in the bundle: scan it too.
    def walk(prefix: str, value) -> None:
        if isinstance(value, str):
            fields[prefix] = value
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(f"{prefix}.{k}", v)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(f"{prefix}[{i}]", v)
    walk("guide.metadata", plan["guide"].get("metadata") or {})
    walk("poem.metadata", plan["poem"].get("metadata") or {})
    for session in plan.get("sessions", []):
        walk(f"session[{session['id']}].metadata", session.get("metadata") or {})
        for page in session.get("pages", []):
            walk(f"page[{page['id']}].metadata", page.get("metadata") or {})
    return fields


INITIALS_RUN = 8  # eight single letters in a row look like a first-letter key


def validate_reader_text_guide(plan: dict, poem_text_lines: list[str], *, allowed_hosts: set[str],
                               exempt_phrases: list[str] | None = None) -> list[dict]:
    """Blocking issues for a reader-text guide, in Studio's issue shape.

    `poem_text_lines` is the edition text Studio holds privately, one entry
    per guide line in order. It is used to recompute the hashes and to find
    quotations; it is never written into the guide.
    """
    issues: list[dict] = []

    def block(code: str, message: str, target: str) -> None:
        issues.append({"severity": "blocking", "code": code, "message": message, "target": target})

    poem = plan.get("poem", {})
    if plan.get("schemaVersion") != 3 or poem.get("textSource") != "reader":
        block("not_reader_text", "Reader-text checks apply to schemaVersion 3 guides with textSource 'reader'.", "guide")
        return issues
    if "text" in poem:
        block("poem_text_present", "A reader-text guide must not contain poem.text.", "poem")
    lines = sorted(plan.get("lines", []), key=lambda l: l["orderIndex"])
    for line in lines:
        if "text" in line:
            block("line_text_present", "A reader-text guide must not contain line text.", f"line[{line['id']}]")
    if len(poem_text_lines) != len(lines):
        block("edition_line_count", "The edition text and the guide have different numbers of lines.", "poem")
        return issues

    # The readerText block must describe exactly the edition Studio holds.
    try:
        expected = build_reader_text(poem["id"], [LineSpec(l["id"], t) for l, t in zip(lines, poem_text_lines)])
    except ReaderTextError as error:
        block("edition_unusable", str(error), "poem")
        return issues
    rt = poem.get("readerText", {})
    for key in ("algorithm", "wordCount", "sha256", "hints"):
        if rt.get(key) != expected["readerText"][key]:
            block("reader_text_stale", f"readerText.{key} does not match the edition text. Rebuild it.", "poem")
    for line in lines:
        meta = expected["lines"][line["id"]]
        if line.get("wordCount") != meta["wordCount"] or line.get("edgeNumbers") != meta.get("edgeNumbers"):
            block("line_shape_stale", "Line word count or edge numbers do not match the edition.", f"line[{line['id']}]")
    link = rt.get("sourceLink")
    if link:
        host = re.match(r"^https://([^/]+)/", link.get("url", ""))
        if not host or host.group(1).lower() not in allowed_hosts:
            block("source_link_host", "The source link must be https on an allowlisted host.", "poem")

    # Whole-poem pages show the student's text through {{poem}} only.
    line_ids = {l["id"]: l for l in lines}
    for session in plan.get("sessions", []):
        for page in session.get("pages", []):
            target = f"page[{page['id']}]"
            if (page.get("metadata") or {}).get("scope") == "whole_poem" and (page.get("bodyMarkdown") or "").strip() != "{{poem}}":
                block("whole_poem_body", "A whole-poem page body must be exactly {{poem}}.", target)

    fields = reader_facing_fields(plan)
    for name, value in fields.items():
        for m in PLACEHOLDER_PARTS.finditer(value or ""):
            whole, line, a_id, b_id, w_id, w_a, w_b = m.groups()
            ids = [x for x in (line, a_id, b_id, w_id) if x]
            if any(x not in line_ids for x in ids):
                block("placeholder_unknown_line", f"{m.group(0)} names a line that does not exist.", name)
            elif a_id and line_ids[a_id]["orderIndex"] > line_ids[b_id]["orderIndex"]:
                block("placeholder_range", f"{m.group(0)} runs backwards.", name)
            elif w_id:
                a, b = int(w_a), int(w_b or w_a)
                if not 1 <= a <= b <= line_ids[w_id]["wordCount"]:
                    block("placeholder_range", f"{m.group(0)} is outside the line's {line_ids[w_id]['wordCount']} words.", name)
            if whole and not name.endswith("bodyMarkdown"):
                block("placeholder_poem_field", "{{poem}} may appear only in a page body.", name)
        stripped = PLACEHOLDER.sub(" ", value or "")
        if "{{" in stripped:
            block("placeholder_malformed", "A {{…}} placeholder is not recognised.", name)
        singles = 0
        for token in re.findall(r"\S+", stripped):
            singles = singles + 1 if re.fullmatch(r"[A-Za-z][.,;:!?]?", token) else 0
            if singles >= INITIALS_RUN:
                block("initials_key", "This looks like a first-letter key to the poem. The app generates games.", name)
                break

    exempt = [plan["poem"].get("title", "")] + list(exempt_phrases or [])
    for finding in scan_for_quotes("\n".join(poem_text_lines), fields, exempt_phrases=exempt):
        block("quotes_poem", f"Quotes {len(finding.words)} consecutive words of the poem "
              f"(\"{' '.join(finding.words)}\"). Use a placeholder or your own words.", finding.field)
    return issues


def scan_journey(journey: dict, reader_poems: dict[str, str]) -> list[dict]:
    """Journey introductions, notes and closings must not quote reader-text poems.

    `reader_poems` maps poem id to the edition text Studio holds.
    """
    fields: dict[str, str] = {}

    def walk(prefix: str, value) -> None:
        if isinstance(value, str):
            fields[prefix] = value
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(f"{prefix}.{k}", v)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(f"{prefix}[{i}]", v)

    walk("journey", journey)
    issues = []
    for poem_id, text in reader_poems.items():
        for finding in scan_for_quotes(text, fields):
            issues.append({"severity": "blocking", "code": "journey_quotes_poem",
                           "message": f"Quotes {len(finding.words)} words of {poem_id}.", "target": finding.field})
    return issues
