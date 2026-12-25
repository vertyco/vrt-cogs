import pytest

from activityhub.common.looks import BUILTIN_LOOK, PLAYER_ONLY, SettingsError, apply_look_change, effective_look


def test_valid_changes_are_saved():
    change = {
        "theme": "orb",
        "layout": "list",
        "accent": "#abcdef",
        "glow": "#00A8FC",
        "background": "gradient",
        "details": False,
        "sounds": False,
        "fps": False,
    }
    assert apply_look_change({}, change) == change


def test_null_clears_a_field_and_untouched_fields_stay():
    assert apply_look_change({"layout": "list", "details": False}, {"layout": None}) == {"details": False}


@pytest.mark.parametrize(
    "change",
    [
        {"layout": "tiles"},
        {"layout": 1},
        {"background": "light"},
        {"accent": "#12345"},
        {"accent": "red"},
        {"accent": "#GGGGGG"},
        {"glow": "green"},
        {"glow": "#8FDC2"},
        {"details": "yes"},
        {"details": 1},
        {"theme": "xbox"},
        {"theme": True},
        {"sounds": "on"},
        {"sounds": 1},
        {"fps": "show"},
        {"fps": 0},
    ],
)
def test_bad_values_are_refused(change):
    with pytest.raises(SettingsError):
        apply_look_change({}, change)


def test_a_players_own_level_takes_a_volume():
    assert apply_look_change({"layout": "list"}, {"volume": 0}, player=True) == {"layout": "list", "volume": 0}
    assert apply_look_change({}, {"volume": 100}, player=True) == {"volume": 100}
    assert apply_look_change({"volume": 40}, {"volume": None}, player=True) == {}


@pytest.mark.parametrize("change", [{"music": False}, {"gameVolume": 0}, {"motion": "less"}, {"text": "larger"}])
def test_a_players_own_level_takes_their_comfort_settings(change):
    assert apply_look_change({}, change, player=True) == change


@pytest.mark.parametrize("change", [{"music": 1}, {"gameVolume": 101}, {"motion": "none"}, {"text": 2}, {"text": []}])
def test_bad_comfort_settings_are_refused(change):
    with pytest.raises(SettingsError):
        apply_look_change({}, change, player=True)


@pytest.mark.parametrize("change", [{name: BUILTIN_LOOK[name]} for name in PLAYER_ONLY] + [{"volume": None}])
def test_server_and_bot_wide_levels_refuse_what_only_a_player_sets(change):
    with pytest.raises(SettingsError, match=next(iter(change))):
        apply_look_change({}, change)


@pytest.mark.parametrize("volume", [-1, 101, 50.5, True, "50"])
def test_bad_volumes_are_refused(volume):
    with pytest.raises(SettingsError):
        apply_look_change({}, {"volume": volume}, player=True)


def test_unknown_fields_are_refused():
    with pytest.raises(SettingsError, match="Unknown look fields: font"):
        apply_look_change({}, {"font": "Comic Sans"})


def test_a_look_must_be_an_object():
    for change in (None, [], "grid"):
        with pytest.raises(SettingsError):
            apply_look_change({}, change)


def test_a_refused_change_leaves_the_saved_look_alone():
    saved = {"layout": "list"}
    with pytest.raises(SettingsError):
        apply_look_change(saved, {"layout": "grid", "accent": "nope"})
    assert saved == {"layout": "list"}


def test_orb_is_the_default_theme():
    assert effective_look()["theme"] == "orb"


def test_effective_look_falls_back_to_builtin():
    assert effective_look() == BUILTIN_LOOK
    assert effective_look({}, {}, {}) == BUILTIN_LOOK


def test_most_specific_level_wins():
    look = effective_look({"layout": "list", "accent": "#111111"}, {"layout": "compact"}, {"accent": "#222222"})
    assert look == {**BUILTIN_LOOK, "layout": "compact", "accent": "#222222"}


def test_effective_look_ignores_bad_stored_values():
    assert effective_look({"layout": "tiles", "font": "x"}) == BUILTIN_LOOK
