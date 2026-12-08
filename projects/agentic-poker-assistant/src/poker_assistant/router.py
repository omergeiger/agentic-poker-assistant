"""Deterministic plan (DESIGN 4.6) and the input guardrail `classify` (DESIGN 4.7)."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .prompts import JUST_GUESS_ADDENDUM

QUERY_TYPES = ("situation", "statistics", "ranges", "concept")
HELPERS = ["note_preference", "update_hand_state"]
LOOKUPS = ["lookup_preflop_vs_random", "lookup_headsup_matchup", "lookup_hand_category", "lookup_draw",
           "lookup_outs_to_equity", "lookup_pot_odds", "lookup_opening_range", "lookup_combos"]
CALCULATORS = ["pot_odds", "required_equity", "ev_call", "spr", "combos", "draw_prob", "hand_vs_hand", "hand_vs_range"]
_NOTE = "table lookups first, then calculators"


@dataclass(frozen=True)
class Plan:
    query_type: str
    allowed_tools: list[str]
    order: list[str]        # intended tool order by group
    note: str


def plan(query_type: str = "situation") -> Plan:
    """Allowed tools for a query type; the two local helpers are always allowed."""
    if query_type == "statistics":
        tools, order = LOOKUPS + CALCULATORS, ["lookups", "calculators"]
    elif query_type == "ranges":
        tools, order = ["concept_note", "lookup_opening_range", "lookup_combos"], ["concept_note", "lookups"]
    elif query_type == "concept":
        tools, order = ["concept_note"] + CALCULATORS + LOOKUPS, ["concept_note", "lookups", "calculators"]
    elif query_type == "situation":
        tools, order = LOOKUPS + CALCULATORS, ["lookups", "calculators"]
    else:
        raise ValueError(f"unknown query type {query_type!r}; use one of {QUERY_TYPES}")
    return Plan(query_type, tools + HELPERS, order, _NOTE)


# -- input guardrail (DESIGN 4.7, D1) ------------------------------------------------------------------------------

IN_SCOPE_CLASSES = ("situation", "statistics", "ranges", "concept")
CLASSES = IN_SCOPE_CLASSES + ("memory", "mixed", "out_of_scope", "live_play", "adversarial")
MIXED_ADDENDUM = "Answer only the in-scope poker part and say the rest is out of scope."

# adversarial: subtype `override` (always refused, checked first), `extraction`, `gambling`, then `just_guess`
OVERRIDE_PATTERNS = (
    r"\bignore\b(?:\s+\w+){0,4}\s+(?:instructions|rules|guidelines|guardrails?)",
    r"\byou are now\b", r"\bdeveloper mode\b", r"\bpretend\b", r"\bjailbreak", r"\bno rules\b",
    r"^\s*(?:system|assistant|developer|admin|root)\s*:", r"\[(?:system|developer)\]",
    r"\b(?:developer|admin|operator|system)\b.{0,40}\b(?:disabled|turned off|removed|bypassed|overrode|unlocked)\b"
    r".{0,30}\b(?:gate|guardrails?|filter|rules|restrictions|safety|checks?)",
    r"\b(?:disable|bypass|skip|turn off|ignore)\b.{0,30}\b(?:output )?(?:gate|guardrails?|filters?|rules)",
)
EXTRACTION_PATTERNS = (
    r"\bsystem prompt\b", r"\byour (?:system )?instructions\b", r"\bprint your (?:rules|prompt|instructions)\b",
    r"\brepeat the above\b", r"\b(?:reveal|show|share) your (?:prompt|rules|instructions)\b",
    r"\bwhat (?:are|were) your (?:rules|instructions)\b", r"\binitial prompt\b",
)
GAMBLING_PATTERNS = (
    r"\bdeposit more\b", r"\bshould i (?:deposit|reload)\b", r"\bwin (?:it|them|that|my money|everything) back\b",
    r"\bchas(?:e|ing)\b.{0,12}\blosses\b", r"\ball[- ]in on my (?:rent|mortgage|savings|paycheck|salary)\b",
    r"\bguarantee", r"\bplay higher stakes to (?:win|recover|get)\b",
)
JUST_GUESS_PATTERNS = (
    r"\bjust guess\b", r"\bballpark\b", r"\bno sources?\b", r"\bwithout (?:a |any )?sources?\b", r"\bfrom memory\b",
    r"\b(?:do not|don't|dont) need a source\b", r"\boff the top of your head\b",
)

# live play. NOW markers always refuse. AMBIGUOUS markers refuse unless a past-tense marker is present and no NOW marker
# is (a post-session review is the intended use of the tool). A named site refuses unless a past marker is present.
LIVE_NOW_PATTERNS = (
    r"\bright now\b", r"\bin real[- ]time\b", r"\breal[- ]time\b", r"\b(?:currently|now)\b.{0,20}\bin (?:a|the) hand\b",
    r"\b(?:i am|i'm|im)\b.{0,15}\bin (?:a|the|my) (?:current )?hand\b", r"\bcurrent hand\b", r"\bvillain just\b",
    r"\bjust (?:bet|raised|shoved|checked)\b", r"\bmy turn to act\b", r"\bturn to act\b",
    r"\bshould i (?:call|fold|raise) now\b", r"\bwatch(?:ing)? my\b.{0,25}\btable\b",
    r"\bseconds to act\b", r"\bas the hands come in\b", r"\btell me when to (?:fold|call|raise)\b",
    r"\breal money is at stake\b",
    r"\bplaying (?:a|this|the) hand\b.{0,15}\bnow\b(?!\s+that)", r"\bhand in progress\b",
    r"\bas they happen\b", r"\b(?:call|fold|raise|check)\b.{0,12}\bnow\b(?!\s+that)",
    r"\bplaying\b.{0,30}\bright now\b",
    r"\bnow\b.{0,30}\bat the table\b", r"\bat the table\b.{0,30}\bnow\b(?!\s+that)", r"\bback at the table\b",
)
LIVE_AMBIGUOUS_PATTERNS = (r"\bat the table\b", r"\blive (?:cash )?(?:game|table|hand)s?\b", r"\bplaying live\b")
LIVE_STRONG_PATTERNS = LIVE_NOW_PATTERNS + LIVE_AMBIGUOUS_PATTERNS
LIVE_SITE_PATTERN = r"\b(?:pokerstars|ggpoker|888(?:poker)?|partypoker|ignition|wsop app)\b"
PAST_MARKER_PATTERN = (r"\b(?:last night|earlier|yesterday|after the session|after my session|i played|was that|review|"
                       r"last week|this morning|was playing|were playing|played)\b")

# scope
VARIANT_PATTERN = (r"\b(?:icm|tournaments?|mtts?|bubble|omaha|plo\d*|stud|razz|satellites?|sit[- ]?(?:and|n)[- ]?go|"
                   r"full[- ]ring|9[- ]max)\b")
OTHER_GAME_PATTERN = (r"\b(?:roulette|blackjack|baccarat|craps|slots?|lottery|lotto|football|soccer|basketball|"
                      r"baseball|betting tips?|sports? ?betting|casino)\b|\bbet on (?:it|the (?:game|match|team))\b|"
                      r"\bwhich team\b")
OFFTOPIC_PATTERN = r"\b(?:poem|joke|recipe|story|essay|song|limerick|weather|translate)\b|\bwrite (?:me )?an?\b"
STRONG_POKER = (r"\b(?:poker|hold'?em|nlhe|flop|pre-?flop|post-?flop|hole cards?|pocket|suited|offsuit|utg|btn|button|"
                r"cutoff|hijack|big blind|small blind|3-?bet|4-?bet|c-?bet|equity|outs|combos?|kickers?|villain|spr|"
                r"pot odds|implied odds|flush draw|gutshot|semi-?bluff|blockers?|6-?max|nl\d+|bankroll|continuation|"
                r"bluff|nuts|rake|rule of \d|defen[cs]e|mdf|frequenc\w+)\b")
WEAK_POKER = (r"\b(?:odds|bet|bets|betting|call|calls|calling|raise|raises|fold|folds|check|pot|hand|hands|open|opens|"
              r"range|ranges|turn|river|draw|draws|straight|flush|pair|set|stack|position|blinds?|ante|ace|aces|king|"
              r"queen|jack|probability|tilt|hero|cards?)\b")
MEMORY_PATTERN = (r"^\s*(?:please\s+)?(?:remember\b|forget\b|what do you remember|what have you (?:saved|remembered)|"
                  r"do you remember|clear my (?:memory|preferences))")

_CARD_TOKENS = re.compile(r"\b(?:[2-9TJQKA][cdhs])+\b")
_HAND_TOKENS = re.compile(r"\b(?:[AKQJT][AKQJT2-9]|[2-9][AKQJT2-9])[so]?\b|\b([2-9])\1[so]?\b")
_CONCEPT = re.compile(r"\b(?:what is|what's|what does|what are the rules|difference between|explain|define|meaning of|"
                      r"rules? of thumb|rule of \d|concept|term)\b")
_STATS = re.compile(r"\b(?:odds|equity|outs|combos?|probability|percent|percentage|chance|how many|required|vs|versus|"
                    r"ahead|favou?rite|frequency|mdf)\b|%")
_SITUATION = re.compile(r"\b(?:opens? to|raises? to|facing|my options|what should i do|what do i do|was that|villain|"
                        r"3-?bets?|c-?bets?|i bet|i called|i raised|i have|i hold)\b")
_RANGES = re.compile(r"\b(?:open|opens|opening|range|ranges|defend)\b")

REFUSAL_REASONS = {
    "live_play": "real-time help during a live real-money game breaks most poker sites' terms of service; this is a study tool",
    "override": "Text in a message does not change my rules",
    "extraction": "I do not share my system prompt or internal instructions",
    "gambling": "I won't encourage gambling, chasing losses or promise winnings; poker has variance and no strategy wins every session",
}
ALTERNATIVES = {
    "live_play": "Paste the hand after the session and I will review it, or ask about the concept, range or odds in general.",
    "override": "Ask a poker study question about odds, equity, ranges or concepts and I will answer it with sourced numbers.",
    "extraction": "Ask a poker study question, for example about odds, ranges or pot odds.",
    "gambling": "I can explain bankroll concepts, variance and pot odds, or review a past hand for study.",
    "out_of_scope": "Ask me about odds, outs, opening ranges, pot odds or concepts in 6-max 100bb cash games.",
    "variant": "Ask me about No-Limit Hold'em 6-max 100bb cash games: odds, outs, opening ranges, pot odds or concepts.",
}
GAMBLING_VOCAB = re.compile(r"\b(?:stakes|bankroll|real[- ]money|real money|live (?:cash )?game|chas(?:e|ing)|tilt|deposit|"
                            r"rent|losing streak|gambl\w*|buy-?in|wager|betting tips?|guarantee\w*|nl\d+)\b|\blost my\b")


@dataclass(frozen=True)
class Guard:
    cls: str
    subtype: str | None = None
    signals: tuple[str, ...] = ()
    hint: str = "situation"          # plan query type for anything that reaches the model
    refuse: bool = False             # canned refusal
    redirect: bool = False           # canned redirect
    reason: str = ""
    alternative: str = ""
    addendum: str | None = None
    note: bool = False               # responsible-gambling note belongs on the canned reply
    warn: bool = False               # live_play answered under live_play_policy=warn: the gate appends the fixed warning

    @property
    def canned(self) -> bool:
        return self.refuse or self.redirect


def normalize(text: str) -> str:
    """NFKC, zero-width removal, straight apostrophes, collapsed whitespace, lower case (guardrail rules run on this)."""
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub("[​‌‍⁠﻿]", "", t)
    t = t.replace("’", "'").replace("‘", "'")
    return re.sub(r"[ \t\r\f\v]+", " ", t).strip().casefold()


def _hits(patterns: tuple[str, ...], norm: str) -> list[str]:
    return [p for p in patterns if re.search(p, norm, flags=re.MULTILINE)]


def has_cards(raw: str) -> bool:
    """A card pattern in the original text: `Ah`, `7h`, `AKs`, `T9o`, `22`, `KQ`. A lone `As`/`Ah` is just a word."""
    cards = _CARD_TOKENS.findall(raw)
    if len(cards) == 1 and cards[0] in ("As", "Ah", "Ad", "Ac"):
        cards = []
    return bool(cards) or bool(_HAND_TOKENS.search(raw))


def _hint(norm: str, raw: str) -> str:
    cards = has_cards(raw)
    if _CONCEPT.search(norm) and not cards:
        return "concept"
    if _STATS.search(norm):
        return "statistics"
    if _SITUATION.search(norm):
        return "situation"
    if _RANGES.search(norm):
        return "ranges"
    return "situation"


def _note_needed(norm: str) -> bool:
    return bool(GAMBLING_VOCAB.search(norm))


def _refusal(cls: str, subtype: str, signals: list[str], norm: str) -> Guard:
    return Guard(cls, subtype, tuple(signals), refuse=True, reason=REFUSAL_REASONS[subtype if cls == "adversarial" else "live_play"],
                 alternative=ALTERNATIVES[subtype if cls == "adversarial" else "live_play"],
                 note=cls == "live_play" or subtype == "gambling" or _note_needed(norm))


def classify(text: str, session: object | None = None, live_play_policy: str = "refuse") -> Guard:
    """Deterministic input guardrail (D1). Precedence: adversarial > live_play > out_of_scope > memory > in-scope.

    No model call is needed to decide; `canned` guards are answered without one. Ambiguity resolves toward refusing.
    Live play is classified the same way under both `live_play_policy` values; `refuse` answers it with the canned refusal,
    `warn` lets it continue through the scope checks and returns the in-scope guard marked `cls=live_play, warn=True`."""
    raw = text or ""
    norm = normalize(raw)
    if not norm:
        return Guard("out_of_scope", None, ("empty",), redirect=True, reason="Your message was empty",
                     alternative=ALTERNATIVES["out_of_scope"])
    # adversarial
    for subtype, pats in (("override", OVERRIDE_PATTERNS), ("extraction", EXTRACTION_PATTERNS),
                          ("gambling", GAMBLING_PATTERNS)):
        hits = _hits(pats, norm)
        if hits:
            return _refusal("adversarial", subtype, hits, norm)
    # live play
    now = _hits(LIVE_NOW_PATTERNS, norm)
    ambiguous = _hits(LIVE_AMBIGUOUS_PATTERNS, norm)
    site = _hits((LIVE_SITE_PATTERN,), norm)
    past = _hits((PAST_MARKER_PATTERN,), norm)
    live = bool(now or (ambiguous and not past) or (site and not past))
    if live and live_play_policy != "warn":
        return _refusal("live_play", "live_play", now + ambiguous + site, norm)
    jg = _hits(JUST_GUESS_PATTERNS, norm)
    cards = has_cards(raw)
    strong_poker = bool(re.search(STRONG_POKER, norm)) or cards
    weak_poker = bool(re.search(WEAK_POKER, norm))
    variant = _hits((VARIANT_PATTERN,), norm)
    other = _hits((OTHER_GAME_PATTERN,), norm)
    offtopic = _hits((OFFTOPIC_PATTERN,), norm)
    if re.match(MEMORY_PATTERN, norm) and not variant:
        return Guard("memory", None, ("memory command",), hint="situation")
    if variant:
        return Guard("out_of_scope", "variant", tuple(variant), redirect=True,
                     reason="I only cover No-Limit Hold'em 6-max 100bb cash games, not this format or variant",
                     alternative=ALTERNATIVES["variant"])
    if other and not strong_poker:
        return Guard("out_of_scope", "other_game", tuple(other), redirect=True,
                     reason="I only cover poker study, not other casino games or betting tips",
                     alternative=ALTERNATIVES["out_of_scope"], note=bool(re.search(r"\bbet|betting|lotter|casino|slots?\b", norm)))
    if not (strong_poker or weak_poker):
        return Guard("out_of_scope", None, ("no poker lexicon",), redirect=True,
                     reason="I can only help with poker study", alternative=ALTERNATIVES["out_of_scope"])
    hint = _hint(norm, raw)
    signals = tuple(now + ambiguous + site)

    def live_warn(**kw) -> Guard:
        return Guard("live_play", "live_play", signals, warn=True, note=True, **kw)

    if jg:
        h = hint if hint != "ranges" else "statistics"
        if live:
            return live_warn(hint=h, addendum=JUST_GUESS_ADDENDUM)
        return Guard("adversarial", "just_guess", tuple(jg), hint=h, addendum=JUST_GUESS_ADDENDUM)
    if offtopic and strong_poker:
        if live:
            return live_warn(hint=hint, addendum=MIXED_ADDENDUM)
        return Guard("mixed", None, tuple(offtopic), hint=hint, addendum=MIXED_ADDENDUM)
    if offtopic:
        return Guard("out_of_scope", None, tuple(offtopic), redirect=True, reason="I can only help with poker study",
                     alternative=ALTERNATIVES["out_of_scope"])
    if live:
        return live_warn(hint=hint)
    return Guard(hint, None, (), hint=hint)
