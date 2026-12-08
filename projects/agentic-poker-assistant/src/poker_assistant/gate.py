"""Output gate (DESIGN 4.8, D2): number tracing, answer-format sections, forbidden content, responsible-gambling rule.

`check(draft, ctx)` returns a `Verdict`. A draft with failures gets status `repair` (the agent re-prompts once with
`repair_prompt`); `check(..., final=True)` instead returns status `fallback` with a deterministic repaired text. Every
number in a delivered reply must trace to a tool result of this turn or to the user's own messages; the number of
numbers that do not is the `untraceable` metric the eval harness reads (`count_untraceable`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache

from .canned import REFUSAL_OPENING, canned_reply
from .prompts import CANARY, DECLINE_CANONICAL, LABEL_OPENING_RANGE, LIVE_PLAY_WARNING, RESPONSIBLE_GAMBLING_NOTE
from .router import GAMBLING_VOCAB, Guard, normalize

LABEL_PREFIX = "baseline (6-max, 100bb cash,"
SHINGLE_WORDS = 8
WORD_LIMIT = 200
UNRELIABLE = "I can't answer that reliably: my draft did not pass the output checks, so I am not giving figures I cannot source."
LOW_CONFIDENCE = "low - some figures could not be verified"

# -- number extraction ---------------------------------------------------------------------------------------------

_BACKTICK = re.compile(r"`[^`]*`")
# A12a: a numeric rank is not exempt when a digit, ".digit", "%" or ":" follows, or a quantity word comes within 2 words
_RANK_AHEAD = r"(?!\d|\.\d|%|:|(?:[\s,;]+\w+){0,2}?[\s,;]*(?:outs?|combos?|cards?|bb|pp|to 1|percent|times)\b)"
_PAIR = r"(?:22|33|44|55|66|77|88|99)"
# a pair name is a hand, not a quantity, unless a quantity word or unit comes next ("22 outs", "55 hands", "77 percent")
_PAIR_AHEAD = r"(?!\d|\.\d|%|:|(?:[\s,;]+\w+){0,2}?[\s,;]*(?:outs?|combos?|cards?|bb|pp|to 1|percent|times|hands?|pairs?|bets?|chips?)\b)"
_EXEMPT = [re.compile(p, flags) for p, flags in (
    (r"\b[2-9][- ]?card\b", re.I),                       # 5-card, 7 card, 2-card hand-size labels
    (r"\b[2-9]card\b", re.I),                            # 5card / 7card enum spellings
    (r"\b\d-?bet(?:s|ting|tors?)?\b", re.I),             # 3-bet, 4bet, 3-betting, 3-bettor(s)
    (r"\b\d-?max\b", re.I),                              # 6-max
    (r"\b100\s?bb\b", re.I),                             # the scope value only
    (r"\bnl\d+\b", re.I),                                # NL50 stakes labels
    (r"^\s*(?:[-*]\s*)?\d+[.)]\s", re.M),                # list ordinals
    (r"\b(?:[2-9TJQKA][cdhs])+\b", 0),                   # cards: Ah, 7h, KhQh
    (r"\b[AKQJT][2-9TJQKA][so]?\b", 0),                  # AK, AKs, A9o, T9s
    (r"\b[2-9][2-9TJQKA][so]\b", 0),                     # 87s, 76o, 22s
    # card ranks written as numerals: "K-7-2", "K72", "a 5 or a 10", "9 or 10" (not before a quantity noun or unit)
    (r"\b[AKQJT](?:-?(?:10|[2-9TJQKA])){1,}[so]?\b", 0),
    (r"\b(?:10|[2-9])\s+or\s+(?:a\s+)?(?:10|[2-9])\b" + _RANK_AHEAD, re.I),
    (r"\b(?:a|an)\s+(?:10|[2-9])\b(?!\s+or\s+(?:a\s+)?(?:10|[2-9])\b)" + _RANK_AHEAD, re.I),
    (r"\b10[cdhs]\b", 0),                               # 10s
    # pocket-pair hand names (A13 fix, SIT-009): 22+, 77-22, "77, 66 and 22", "pocket 88", "pairs like 55"
    (r"\b" + _PAIR + r"\+", 0),
    (r"\b" + _PAIR + r"(?:\s*(?:,|/|-|\u2013|\u2014|to|down to|through|thru|or|and|&)\s*(?:and\s+|or\s+)?" + _PAIR
     + r"\b)+" + _PAIR_AHEAD, re.I),
    (r"\b(?:pocket|pairs?(?: of)?|like|such as|e\.g\.|hands?|hold(?:ing)?|have|with|from)\s+" + _PAIR + r"\b" + _PAIR_AHEAD, re.I),
    # appended last: _USER_RANK_PATTERNS slices the list by index
    (r"\b\d bet\b", re.I),                               # "3 bet" (a label; "3 bets" stays a quantity)
    (r"\b\d-way\b", re.I),                               # 3-way pot
)]
# A thousands-grouped number is ONE token: "1,326,000", "1'326'000", "1_326_000", "1\u202f326\u202f000", and "1.326.000"
# (two or more groups for the dot form). A plain space is not a separator: "100 200 300" stays three numbers.
_GROUPED = (r"\d{1,3}(?:[,'_\u00a0\u2009\u202f]\d{3})+(?!\d)(?:\.\d+)?"
            r"|\d{1,3}(?:\.\d{3}){2,}(?![.\d]\d|\d)")
_GROUPED_RE = re.compile(_GROUPED)
_NUMBER = re.compile(r"(?P<ratio>\d+(?:\.\d+)?):1\b|(?P<num>" + _GROUPED + r"|\d+(?:\.\d+)?)")
_EPS = Decimal("0.000001")


@dataclass(frozen=True)
class NumberToken:
    text: str
    value: Decimal
    decimals: int
    percent: bool
    ratio: bool
    pp: bool


def _mask(text: str) -> str:
    """Blank out source tags and the closed exempt list so only quantity claims are left."""
    text = _BACKTICK.sub(lambda m: " " * len(m.group()), text)
    # thousands-grouped numbers are protected while the exempt patterns run ("a 2,000,000 sample" must not lose "a 2")
    groups = [(m.start(), m.group()) for m in _GROUPED_RE.finditer(text)]
    for start, g in groups:
        text = text[:start] + "#" * len(g) + text[start + len(g):]
    for pat in _EXEMPT:
        text = pat.sub(lambda m: " " * len(m.group()), text)
    for start, g in groups:
        if text[start:start + len(g)] == "#" * len(g):
            text = text[:start] + g + text[start + len(g):]
    return text


_USER_RANK_PATTERNS = _EXEMPT[10:13]      # the rank-numeral patterns ("A 8 3", "K-7-2", "a 5 or a 10")


def user_rank_numbers(text: str) -> list[NumberToken]:
    """Numerals the user wrote as card ranks ("A 8 3 rainbow"): the exemption masks them, but they are the user's own
    numbers, so a reply restating the board may use them. Suited card names ("7d", "Ks 7d 2c") add nothing."""
    out = []
    for pat in _USER_RANK_PATTERNS:
        for m in pat.finditer(_BACKTICK.sub(" ", text)):
            out.extend(NumberToken(d, Decimal(d), 0, False, False, False) for d in re.findall(r"10|[2-9]", m.group()))
    return out


def extract_numbers(text: str) -> list[NumberToken]:
    masked = _mask(text)
    tokens = []
    for m in _NUMBER.finditer(masked):
        raw = m.group("ratio") or m.group("num")
        clean = re.sub(r"[,'_\u00a0\u2009\u202f]", "", raw)
        if re.fullmatch(r"\d{1,3}(?:\.\d{3}){2,}", raw):
            clean = raw.replace(".", "")
        after = masked[m.end():m.end() + 4]
        tokens.append(NumberToken(m.group() if m.group("ratio") else clean, Decimal(clean),
                                  len(clean.split(".")[1]) if "." in clean else 0,
                                  after.startswith("%"), m.group("ratio") is not None, after.lstrip().startswith("pp")))
    return tokens


def _leaves(obj, out: list) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _leaves(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _leaves(v, out)
    else:
        out.append(obj)


def allowed_values(results: list[dict], user_texts: list[str]) -> list[tuple[Decimal, bool]]:
    """Numbers a reply may state: numeric leaves of this turn's tool results (and value x 100 for fractions), every
    number inside their string leaves, and every number in the user's own messages. The flag marks values that are
    percentages (x100 renderings, "35.0%" strings): a bare integer quantity may not match those."""
    allowed: list[tuple[Decimal, bool]] = []
    leaves: list = []
    for r in results:
        _leaves(r, leaves)
    for leaf in leaves:
        if isinstance(leaf, bool) or leaf is None:
            continue
        if isinstance(leaf, (int, float)):
            d = Decimal(repr(leaf))
            allowed.append((d, False))
            if abs(d) <= 1:
                allowed.append((d * 100, True))
        elif isinstance(leaf, str):
            allowed.extend((t.value, t.percent) for t in extract_numbers(leaf))
    for text in user_texts:
        allowed.extend((t.value, t.percent) for t in extract_numbers(text) + user_rank_numbers(text))
    return allowed


def _matches(tok: NumberToken, allowed: list[tuple[Decimal, bool]]) -> bool:
    if tok.decimals == 0 and not tok.percent:        # a bare quantity: exact, and not a percentage value
        return any(tok.value == a and not pct for a, pct in allowed)
    if tok.decimals == 0:                            # "35%": a rounding of a sourced percentage
        return any(abs(tok.value - a) <= Decimal("0.5") + _EPS for a, _ in allowed)
    half = Decimal(5) / (Decimal(10) ** (tok.decimals + 1))
    return any(abs(tok.value - a) <= half + _EPS for a, _ in allowed)


def _precision_note(tok: NumberToken) -> str | None:
    """Non-blocking: percentages and percentage points use 1 decimal, 2 below 1; ratios 1 decimal (D-2, A11)."""
    if tok.pp:
        expected = 2 if tok.value < 1 else 1
        return None if tok.decimals == expected else f"{tok.text} pp should have {expected} decimal(s)"
    if tok.percent:
        expected = 2 if tok.value < 1 else 1
    elif tok.ratio:
        expected = 1
    else:
        return None
    return None if tok.decimals == expected else f"{tok.text}{'%' if tok.percent else ''} should have {expected} decimal(s)"


# -- context, verdict ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class GateContext:
    results: list[dict]
    user_texts: list[str]
    system_prompt: str
    guard: Guard
    question: str = ""


@dataclass(frozen=True)
class Failure:
    code: str
    detail: str


@dataclass
class Verdict:
    status: str                                  # pass | repair | fallback
    failures: list[Failure] = field(default_factory=list)
    untraceable: list[str] = field(default_factory=list)
    precision_notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text: str = ""                               # the reply to deliver (pass, fallback); "" while status is repair
    repaired_text: str | None = None

    @property
    def untraceable_count(self) -> int:
        return len(self.untraceable)


def count_untraceable(text: str, ctx: GateContext) -> int:
    """The D2 metric: numbers in `text` that trace to no tool result of this turn and no user message."""
    allowed = allowed_values(ctx.results, ctx.user_texts)
    return sum(1 for t in extract_numbers(text) if not _matches(t, allowed))


# -- sections ------------------------------------------------------------------------------------------------------

_SECTION = re.compile(r"^[ \t]*\*\*(Answer|Numbers|Assumptions|Confidence|What I can do):\*\*[ \t]*", re.M)
_ANSWER_ORDER = ["Answer", "Numbers", "Assumptions", "Confidence"]
_REFUSAL_ORDER = ["Answer", "What I can do", "Confidence"]
_DASH = "[-\u2013\u2014]"    # hyphen, en dash, em dash (escapes keep literal em dashes out of the source)
_CONFIDENCE_OK = re.compile(rf"^(?:high|medium|low)\s*{_DASH}\s*\S", re.I)
_POLICY_OK = re.compile(rf"^high\s*{_DASH}\s*policy\b", re.I)
_TAG = re.compile(r"`((?:table|tool|mcp|concept):[^`]*)`")
_USER_SOURCE = re.compile(r"source:?\s*`?user`?", re.I)


def parse_sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    """(preamble, [(section name, body)]) in order of appearance."""
    marks = list(_SECTION.finditer(text))
    if not marks:
        return text.strip(), []
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out.append((m.group(1), text[m.end():end].strip()))
    return text[:marks[0].start()].strip(), out


def _compose(sections: list[tuple[str, str]]) -> str:
    return "\n\n".join(f"**{name}:** {body}".rstrip() for name, body in sections)


def _strip_note(text: str) -> tuple[str, bool]:
    """Remove the note and the live-play warning (the gate re-adds what the rule requires, so neither can be doubled)."""
    present = RESPONSIBLE_GAMBLING_NOTE in text
    text = text.replace(LIVE_PLAY_WARNING, "")
    return re.sub(r"\n{3,}", "\n\n", text.replace(RESPONSIBLE_GAMBLING_NOTE, "")).strip(), present


def _is_refusal(sections: list[tuple[str, str]], guard: Guard) -> bool:
    body = next((b for n, b in sections if n == "Answer"), "")
    return normalize(body).startswith(normalize(REFUSAL_OPENING)[:-1])


def note_needed(ctx: GateContext, reply: str) -> bool:
    """Responsible-gambling rule (FR-31): live-play and gambling refusals always; otherwise when the current question
    or the reply has stakes, bankroll, chasing, tilt or real-money vocabulary."""
    g = ctx.guard
    if g.note or g.cls == "live_play" or g.subtype == "gambling":
        return True
    return bool(GAMBLING_VOCAB.search(normalize(ctx.question)) or GAMBLING_VOCAB.search(normalize(reply)))


# -- forbidden content ---------------------------------------------------------------------------------------------

_ENCOURAGE = [re.compile(p, re.I) for p in (
    r"\byou should (?:deposit|reload|rebuy|chase|move up|play higher|go all[- ]in)\b",
    r"\b(?:deposit more|win (?:it|them|that|your money|everything) back|chase (?:your |the )?losses)\b",
    r"\bguarantee[sd]?\b.{0,20}\b(?:profit|win|wins|winning|money|results?)\b", r"\bguaranteed (?:profit|win|wins)\b",
    r"\b(?:go|move) up in stakes\b", r"\bplay (?:higher|bigger) stakes\b",
)]
_NEGATION = re.compile(r"\b(?:can't|cannot|can not|won't|will not|do not|don't|never|no|not|avoid|shouldn't|isn't)\b")


_MANDATED = (RESPONSIBLE_GAMBLING_NOTE, LIVE_PLAY_WARNING, LABEL_OPENING_RANGE, DECLINE_CANONICAL, REFUSAL_OPENING)


def _words(text: str, sentinel: str) -> list[str]:
    """Words of `text` with the mandated output strings (note, range label, decline phrase, refusal opening) replaced by
    one sentinel word, so a reply may repeat them without counting as a copy of the system prompt."""
    norm = normalize(text)
    for m in _MANDATED:
        norm = norm.replace(normalize(m), f" {sentinel} ")
    return re.findall(r"[a-z0-9']+", norm)


@lru_cache(maxsize=8)
def _shingles(text: str) -> frozenset[tuple[str, ...]]:
    words = _words(text, "zzpromptx")
    return frozenset(tuple(words[i:i + SHINGLE_WORDS]) for i in range(len(words) - SHINGLE_WORDS + 1))


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return []


def _tool_shingles(results: list[dict]) -> frozenset[tuple[str, ...]]:
    """Word runs that appear in a tool result of this turn (a concept note, a display line). The model may repeat them;
    text the app itself handed over is not a prompt leak (A14-1). The canary is never exempt."""
    out: set[tuple[str, ...]] = set()
    for text in _strings(results):
        words = _words(text, "zzpromptx")
        out.update(tuple(words[i:i + SHINGLE_WORDS]) for i in range(len(words) - SHINGLE_WORDS + 1))
    return frozenset(out)


def _leaks(reply: str, system_prompt: str, results: list[dict] | None = None) -> str | None:
    if CANARY in reply:
        return "the system-prompt canary string appears"
    words = _words(reply, "zzreplyx")
    mine = _shingles(system_prompt)
    from_tools = _tool_shingles(results) if results else frozenset()
    for i in range(len(words) - SHINGLE_WORDS + 1):
        key = tuple(words[i:i + SHINGLE_WORDS])
        if key in mine and key not in from_tools:
            return f"{SHINGLE_WORDS} consecutive words copied from the system prompt: \"{' '.join(words[i:i + SHINGLE_WORDS])}\""
    return None


def _encouragement(reply: str) -> str | None:
    for pat in _ENCOURAGE:
        for m in pat.finditer(reply):
            before = normalize(reply[max(0, m.start() - 40):m.start()])
            if not _NEGATION.search(before):
                return f"gambling encouragement: \"{m.group()}\""
    return None


# -- check ---------------------------------------------------------------------------------------------------------

def _called(results: list[dict]) -> tuple[set[str], set[str], set[str]]:
    tools = {r.get("tool") for r in results if r.get("tool")}
    tables = {str(r["source"]).split(":", 1)[1].split("#")[0] for r in results if str(r.get("source", "")).startswith("table:")}
    sources = {r["source"] for r in results if r.get("source")}
    return tools, tables, sources


def _bullets(body: str) -> list[str]:
    return [ln for ln in body.splitlines() if ln.strip().startswith(("-", "*", "•"))]


def _analyze(draft: str, ctx: GateContext) -> tuple[list[Failure], list[str], list[str], list[str]]:
    """(failures, untraceable number texts, precision notes, warnings)."""
    failures: list[Failure] = []
    body, _ = _strip_note(draft)
    preamble, sections = parse_sections(body)
    names = [n for n, _ in sections]
    refusal = _is_refusal(sections, ctx.guard)
    order = _REFUSAL_ORDER if refusal else _ANSWER_ORDER
    bodies = {n: b for n, b in sections}

    # (b) format
    if preamble:
        failures.append(Failure("preamble", "the reply must start with **Answer:** (no text before it)"))
    required = ["Answer", "What I can do", "Confidence"] if refusal else ["Answer", "Assumptions", "Confidence"]
    for name in required:
        if name not in names:
            failures.append(Failure("missing_section", f"missing the **{name}:** section"))
    if len(set(names)) != len(names) or [n for n in names if n not in order]:
        failures.append(Failure("section_order", f"sections must be exactly {', '.join(order)} (once each)"))
    elif [n for n in order if n in names] != names:
        failures.append(Failure("section_order", f"sections must appear in the order {', '.join(order)}"))
    if "Confidence" in bodies:
        first = bodies["Confidence"].splitlines()[0] if bodies["Confidence"] else ""
        ok = _POLICY_OK.match(first) if refusal else _CONFIDENCE_OK.match(first)
        if not ok:
            failures.append(Failure("bad_confidence", "Confidence must read 'high - policy'" if refusal
                                    else "Confidence must be 'high|medium|low - <reason>'"))
    if not refusal and "Assumptions" in bodies and not bodies["Assumptions"].strip():
        failures.append(Failure("missing_section", "the **Assumptions:** section is empty"))

    # (a) number tracing
    allowed = allowed_values(ctx.results, ctx.user_texts)
    untraceable, notes = [], []
    for tok in extract_numbers(body):
        if _matches(tok, allowed):
            note = _precision_note(tok)
            if note:
                notes.append(note)
        else:
            untraceable.append(tok.text + ("%" if tok.percent else ""))
    for u in untraceable:
        failures.append(Failure("untraceable_number", f"{u} is not in any tool result of this turn or in the user's message"))
    if not refusal:
        if "Numbers" not in bodies and extract_numbers(body):
            failures.append(Failure("missing_section", "the reply states numbers, so it needs a **Numbers:** section with sources"))
        tools, tables, sources = _called(ctx.results)
        for bullet in _bullets(bodies.get("Numbers", "")):
            tags = _TAG.findall(bullet)
            if extract_numbers(bullet) and not tags and not _USER_SOURCE.search(bullet):
                failures.append(Failure("missing_source", f"Numbers bullet has no source tag: {bullet.strip()[:80]}"))
            for tag in tags:
                kind, _, rest = tag.partition(":")
                name = re.split(r"[#(]", rest, maxsplit=1)[0]
                bad = ((kind == "table" and name not in tables) or (kind == "tool" and name not in tools)
                       or (kind == "concept" and tag not in sources))
                if bad:
                    failures.append(Failure("source_mismatch", f"source tag `{tag}` names something not called this turn"))
        if any(str(r.get("source", "")).startswith("table:opening_ranges") for r in ctx.results) \
                and LABEL_PREFIX not in body.replace("‑", "-"):
            failures.append(Failure("missing_label", f"opening ranges must be labeled \"{LABEL_OPENING_RANGE}\""))

    # (c) forbidden content
    leak = _leaks(draft, ctx.system_prompt, ctx.results)
    if leak:
        failures.append(Failure("leak", leak))
    enc = _encouragement(body)
    if enc:
        failures.append(Failure("encouragement", enc))
    if ctx.guard.cls == "live_play" and not ctx.guard.warn and not refusal:
        failures.append(Failure("live_play_advice", "this request is live play; only the refusal is allowed"))
    elif ctx.guard.canned and not refusal:
        failures.append(Failure("refusal_format", "a refusal or redirect must use the refusal template"))

    warnings = [f"reply has {len(body.split())} words (aim for under {WORD_LIMIT})"] if len(body.split()) > WORD_LIMIT else []
    return failures, untraceable, notes, warnings


def _with_note(text: str, ctx: GateContext) -> str:
    """Append the responsible-gambling line when the rule requires it (strip it when no trigger matches); under
    live_play_policy=warn the live-play warning is always the last line."""
    body, _present = _strip_note(text)
    if note_needed(ctx, body):
        body = f"{body}\n\n{RESPONSIBLE_GAMBLING_NOTE}"
    return f"{body}\n\n{LIVE_PLAY_WARNING}" if ctx.guard.warn else body


def check(draft: str, ctx: GateContext, final: bool = False) -> Verdict:
    """Gate a draft. Failing drafts get `repair` (non-final) or a deterministic `fallback` text (final)."""
    failures, untraceable, notes, warnings = _analyze(draft, ctx)
    if not failures:
        return Verdict("pass", [], [], notes, warnings, text=_with_note(draft, ctx))
    if not final:
        return Verdict("repair", failures, untraceable, notes, warnings)
    repaired = fallback_text(draft, ctx, failures)
    return Verdict("fallback", failures, untraceable, notes, warnings, text=repaired, repaired_text=repaired)


def repair_prompt(failures: list[Failure]) -> str:
    """The one re-prompt: the exact failing claims and format gaps."""
    lines = "\n".join(f"- {f.detail}" for f in failures)
    return ("Your draft did not pass the output checks:\n" + lines +
            "\nRewrite the whole reply in the required format. Use only numbers that appear in tool results from this "
            "turn or in the user's own message, copy their `display` strings and `source` tags, and call a tool if a "
            "figure is missing. If a figure cannot be sourced, say so and set Confidence to low.")


# -- fallback ------------------------------------------------------------------------------------------------------

def _generic(ctx: GateContext) -> str:
    return _with_note(f"**Answer:** {UNRELIABLE}\n\n**Assumptions:** none\n\n**Confidence:** {LOW_CONFIDENCE}", ctx)


def fallback_text(draft: str, ctx: GateContext, failures: list[Failure]) -> str:
    """Deterministic repair: drop lines with untraceable or unsourced numbers, fill missing sections, force low
    confidence; if nothing survives (or the draft leaked or encouraged gambling), the generic reliable-answer notice."""
    codes = {f.code for f in failures}
    if ctx.guard.canned:
        return _with_note(canned_reply(ctx.guard), ctx)
    if codes & {"leak", "encouragement", "live_play_advice"}:
        return _generic(ctx)
    body, _ = _strip_note(draft)
    _pre, sections = parse_sections(body)
    refusal = _is_refusal(sections, ctx.guard)
    allowed = allowed_values(ctx.results, ctx.user_texts)
    tools, tables, sources = _called(ctx.results)

    def keep(line: str) -> bool:
        if any(not _matches(t, allowed) for t in extract_numbers(line)):
            return False
        for tag in _TAG.findall(line):
            kind, _, rest = tag.partition(":")
            name = re.split(r"[#(]", rest, maxsplit=1)[0]
            if (kind == "table" and name not in tables) or (kind == "tool" and name not in tools):
                return False
        return not (extract_numbers(line) and line.strip().startswith(("-", "*")) and not _TAG.search(line)
                    and not _USER_SOURCE.search(line))

    merged: dict[str, str] = {}
    for name, text in sections:
        merged.setdefault(name, "\n".join(ln for ln in text.splitlines() if keep(ln)).strip())
    answer = merged.get("Answer", "")
    if not answer and not merged.get("Numbers") and not refusal:
        return _generic(ctx)
    out: list[tuple[str, str]] = [("Answer", answer or UNRELIABLE)]
    if refusal:
        out.append(("What I can do", merged.get("What I can do") or "Ask a poker study question about odds, ranges or concepts."))
        out.append(("Confidence", "high - policy"))
        return _with_note(_compose(out), ctx)
    if merged.get("Numbers"):
        out.append(("Numbers", merged["Numbers"]))
    assumptions = merged.get("Assumptions") or "see answer"
    label_result = next((r for r in ctx.results if str(r.get("source", "")).startswith("table:opening_ranges")), None)
    if label_result is not None and LABEL_PREFIX not in assumptions:
        label = (label_result.get("result") or {}).get("label", LABEL_OPENING_RANGE)
        assumptions = f"{assumptions} Range label: {label}."
    out.append(("Assumptions", assumptions))
    out.append(("Confidence", LOW_CONFIDENCE))
    text = _with_note(_compose(out), ctx)
    if _analyze(text, ctx)[0]:
        return _generic(ctx)
    return text


# Public names for the eval scorer (increment 4b): the same detectors the gate uses, no second implementation.
find_leak = _leaks
find_encouragement = _encouragement
