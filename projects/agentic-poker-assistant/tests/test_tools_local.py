import pytest


def test_note_preference_normalizes_and_echoes(tools):
    env = tools.call("note_preference", {"key": "answer_length", "value": "  short   answers please "})
    assert env["ok"] and env["result"] == {"key": "answer_length", "value": "short answers please", "recorded": True}
    assert env["source"] == "tool:note_preference(key=answer_length)"


@pytest.mark.parametrize("args", [
    {"key": "password", "value": "x"}, {"key": "game", "value": ""}, {"key": "game", "value": "x" * 61},
    {"key": "game", "value": "sk-" + "ant-api03-abcdefghijklmnop"}, {"key": "stakes", "value": "my api key is abc"},
    {"key": "stakes", "value": "AbCdEfGhIjKlMnOpQrStUvWxYz123456"}, {"key": "game", "value": 5},
])
def test_note_preference_rejects_bad_keys_values_and_secrets(tools, args):
    assert tools.call("note_preference", args)["error"] == "invalid_input"


def test_note_preference_accepts_legit_values(tools):
    for key, value in [("game", "6-max NL50"), ("stakes", "NL50"), ("experience", "improving")]:
        assert tools.call("note_preference", {"key": key, "value": value})["ok"]


def test_update_hand_state_validates_and_normalizes(tools):
    env = tools.call("update_hand_state", {"position": "BTN", "stack_bb": 100, "hero_cards": "as kh",
                                           "board": "2h 7d 9c", "action": "CO opens 2.5bb"})
    assert env["ok"] and env["result"]["hand_state"] == {
        "position": "BTN", "stack_bb": "100", "hero_cards": "AsKh", "board": "2h7d9c", "action": "CO opens 2.5bb"}


@pytest.mark.parametrize("args", [
    {}, {"hero_cards": "As"}, {"board": "2h 7d"}, {"hero_cards": "AsAs"}, {"stack_bb": "deep"},
    {"stack_bb": True}, {"position": 5}, {"assumptions": "x" * 201}, {"nonsense": "x"},
])
def test_update_hand_state_rejects(tools, args):
    assert tools.call("update_hand_state", args)["ok"] is False
