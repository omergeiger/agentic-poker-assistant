"""render.render_partial: labeled partial answers (DESIGN section 3 step 9)."""
from poker_assistant.render import render_partial


def test_empty_results_say_cannot_answer_and_name_limit():
    t = render_partial([], "step limit")
    assert "can't answer that reliably" in t and "step limit" in t and "**Confidence:** low" in t
    assert "**Numbers:**" not in t


def test_numbers_copied_from_ok_results_only(tools):
    good = tools.call("lookup_draw", {"draw": "flush_draw", "street": "flop->river"})
    bad = tools.call("lookup_draw", {"draw": "nope", "street": "flop->river"})
    t = render_partial([good, bad], "cost cap")
    assert "35.0%" in t and "table:draw_probs#flush_draw|flop->river" in t and "cost cap" in t
    assert t.index("**Answer:**") < t.index("**Numbers:**") < t.index("**Assumptions:**") < t.index("**Confidence:**")
    assert "nope" not in t


def test_multi_row_display(tools):
    t = render_partial([tools.call("lookup_hand_category", {"context": "5card"})], "time limit")
    assert t.count("- ") >= 9
