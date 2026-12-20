import pytest

from vatpilot.tools import Profiles, ToolError, find


def test_default_profiles_are_bundled():
    paths = Profiles().paths()

    assert [path.parent.name for path in paths] == ["printer", "supports", "resin"]


def test_an_unknown_profile_is_refused():
    with pytest.raises(ToolError, match="no such profile"):
        Profiles(resin="unknown").paths()


def test_a_profile_can_be_a_file_of_its_own(tmp_path):
    custom = tmp_path / "my-supports.ini"
    custom.write_text("support_object_elevation = 0\n")

    assert Profiles(supports=str(custom)).paths()[1] == custom


def test_an_environment_variable_overrides_the_path(monkeypatch):
    monkeypatch.setenv("VATPILOT_SLICER", "/opt/custom/vatpilot-slicer")

    assert find("vatpilot-slicer", "VATPILOT_SLICER") == "/opt/custom/vatpilot-slicer"


def test_a_missing_program_names_its_variable(monkeypatch):
    monkeypatch.delenv("VATPILOT_NOPE", raising=False)

    with pytest.raises(ToolError, match="VATPILOT_NOPE"):
        find("no-such-program-anywhere", "VATPILOT_NOPE")
