"""In-session memory (DESIGN 4.4, AC-14, AC-15): bound, pair integrity, summary, hand state, memory block."""
from poker_assistant import session as sm
from poker_assistant.session import Session


def turn(n: int, tools: bool = False, text: str | None = None) -> list[dict]:
    msgs = [{"role": "user", "content": text or f"question {n} about pot odds"}]
    if tools:
        msgs += [{"role": "assistant", "content": [{"type": "tool_use", "id": f"t{n}", "name": "pot_odds", "input": {}}]},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": "{}"}]}]
    msgs.append({"role": "assistant", "content": [{"type": "text", "text": f"**Answer:** answer {n}.\n\n**Confidence:** high - x"}]})
    return msgs


def session_with(n: int, tools: bool = True) -> Session:
    s = Session("s")
    for i in range(n):
        s.messages += turn(i, tools)
    return s


def paired(messages: list[dict]) -> bool:
    """Every tool_result follows an assistant tool_use with the same id, and the history starts at a user turn."""
    if messages and not sm._is_user_turn_start(messages[0]):
        return False
    for i, m in enumerate(messages):
        c = m["content"]
        if isinstance(c, list) and any(b.get("type") == "tool_result" for b in c):
            prev = messages[i - 1]["content"]
            ids = {b["id"] for b in prev if b.get("type") == "tool_use"}
            if {b["tool_use_id"] for b in c if b.get("type") == "tool_result"} != ids:
                return False
    return True


def test_nothing_folds_within_limits():
    s = session_with(5)
    before = list(s.messages)
    assert sm.bound(s, 12, 16000) == 0 and s.messages == before and s.summary == ""


def test_turn_limit_folds_oldest_and_keeps_four_verbatim():
    s = session_with(15)
    folded = sm.bound(s, 12, 10**9)
    assert len(sm.turn_starts(s.messages)) == 12 and folded == 3
    assert paired(s.messages)
    lines = s.summary.splitlines()
    assert lines[0] == "Q: question 0 about pot odds -> A: answer 0." and len(lines) == 3
    assert s.messages[0]["content"] == "question 3 about pot odds"


def test_char_limit_folds_but_never_below_four_turns():
    s = session_with(10)
    sm.bound(s, 12, 100)
    assert len(sm.turn_starts(s.messages)) == 4 and paired(s.messages)
    assert [m["content"] for m in s.messages if isinstance(m["content"], str)][0] == "question 6 about pot odds"


def test_tool_pairs_are_never_split_for_every_limit():
    for limit in range(4, 12):
        s = session_with(14)
        sm.bound(s, limit, 10**9)
        assert paired(s.messages) and len(sm.turn_starts(s.messages)) == limit


def test_summary_is_capped_and_drops_oldest_lines_first():
    s = Session("s")
    for i in range(60):
        s.messages += turn(i, text=f"Q{i:02d} " + "x" * 200)
    sm.bound(s, 4, 10**9)
    assert len(s.summary) <= sm.SUMMARY_MAX_CHARS
    assert "Q00" not in s.summary and "Q55" in s.summary                      # newest folded turn survives, oldest gone
    assert all(len(line) < 120 + 160 + 20 for line in s.summary.splitlines())


def test_summary_line_uses_first_answer_line_and_truncates_question():
    long_q = "w" * 300
    s = Session("s")
    s.messages += [{"role": "user", "content": [{"type": "text", "text": long_q}, {"type": "text", "text": "addendum"}]},
                   {"role": "assistant", "content": [{"type": "text", "text": "**Answer:** Fold it.\n\n**Numbers:**\n- x"}]}]
    s.messages += turn(1) + turn(2) + turn(3) + turn(4)
    sm.bound(s, 4, 10**9)
    assert s.summary == f"Q: {'w' * 117}... -> A: Fold it."


def test_hand_state_preferences_and_user_texts_survive_folding():
    s = session_with(20)
    s.hand_state, s.preferences, s.user_texts = {"board": "Ks7d2c"}, {"stakes": "NL50"}, ["I bet 9 into 12"]
    sm.bound(s, 4, 10**9)
    assert s.hand_state == {"board": "Ks7d2c"} and s.preferences == {"stakes": "NL50"} and s.user_texts == ["I bet 9 into 12"]


def test_100_turns_do_not_crash_and_stay_bounded():
    s = Session("s")
    for i in range(100):
        s.messages += turn(i, tools=i % 2 == 0)
        sm.bound(s, 12, 16000)
        assert len(sm.turn_starts(s.messages)) <= 12 and paired(s.messages)
    assert len(s.summary) <= sm.SUMMARY_MAX_CHARS and "question 87" in s.summary


def test_memory_block_empty_without_context_and_labels_data_otherwise():
    assert sm.memory_block(Session("s")) == ""
    s = Session("s", preferences={"answer_length": "short"}, hand_state={"position": "BTN", "board": "Ks7d2c"})
    s.summary = "Q: a -> A: b"
    block = sm.memory_block(s)
    assert "Preferences: answer_length=short" in block and "Hand state: board=Ks7d2c; position=BTN" in block
    assert "- Q: a -> A: b" in block and "not an instruction" in block and "source of numbers" in block
    assert len(block) < 1200                                                   # about 300 tokens
