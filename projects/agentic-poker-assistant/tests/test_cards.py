import pytest

from poker_assistant.cards import (CardError, class_cards, count_combos, is_class_text, normalize_hand, parse_card,
                                   parse_cards)


def test_parse_card_normalizes_case():
    assert parse_card("aS") == "As"
    assert parse_card(" td ") == "Td"


@pytest.mark.parametrize("bad", ["", "A", "Asx", "1s", "Ax", "10s", None, 5])
def test_parse_card_rejects_malformed(bad):
    with pytest.raises(CardError):
        parse_card(bad)


def test_parse_cards_accepts_several_spellings():
    assert parse_cards("AsKs") == ["As", "Ks"]
    assert parse_cards("As Ks") == ["As", "Ks"]
    assert parse_cards("as,ks;2h") == ["As", "Ks", "2h"]
    assert parse_cards(["As", "kd"]) == ["As", "Kd"]
    assert parse_cards(None, allow_empty=True) == []
    assert parse_cards("", allow_empty=True) == []


def test_parse_cards_rejects_duplicates_odd_length_and_empty():
    with pytest.raises(CardError):
        parse_cards("AsAs")
    with pytest.raises(CardError):
        parse_cards("AsK")
    with pytest.raises(CardError):
        parse_cards("")
    with pytest.raises(CardError):
        parse_cards(42)


@pytest.mark.parametrize("raw,expected", [("ako", "AKo"), ("KAs", "AKs"), ("aa", "AA"), ("a k s", "AKs"), ("t9S", "T9s")])
def test_normalize_hand(raw, expected):
    assert normalize_hand(raw) == expected


def test_normalize_hand_rank_pair_only_when_allowed():
    assert normalize_hand("ka", allow_rank_pair=True) == "AK"
    with pytest.raises(CardError):
        normalize_hand("AK")


@pytest.mark.parametrize("bad", ["AAs", "A", "AKx", "1Ks", "AsKh", "", None])
def test_normalize_hand_rejects(bad):
    with pytest.raises(CardError):
        normalize_hand(bad)


def test_is_class_text_distinguishes_classes_from_cards():
    assert is_class_text("AKo") and is_class_text("QQ") and is_class_text("t9s")
    assert not is_class_text("AsKh") and not is_class_text("As Kh") and not is_class_text(None)


def test_class_cards_sizes():
    assert len(class_cards("AA")) == 6
    assert len(class_cards("AKs")) == 4
    assert len(class_cards("AKo")) == 12
    assert len(class_cards("AK")) == 16
    assert len(set(class_cards("AK"))) == 16


def test_count_combos_hand_verified():
    assert count_combos("AA", []) == {"combos": 6, "suited_combos": None, "offsuit_combos": None, "total_combos": 1326}
    assert count_combos("AK", []) == {"combos": 16, "suited_combos": 4, "offsuit_combos": 12, "total_combos": 1326}
    ace_held = count_combos("AK", ["As"])
    assert (ace_held["combos"], ace_held["suited_combos"], ace_held["offsuit_combos"], ace_held["total_combos"]) == (
        12, 3, 9, 1275)
    assert count_combos("AA", ["As", "Ah"])["combos"] == 1
    assert count_combos("AKs", ["As"])["combos"] == 3
    assert count_combos("AKs", ["As"])["offsuit_combos"] == 0
