"""cf-cli's precheck check list must include every check cf-precheck runs."""

from click.testing import CliRunner

from chipfoundry_cli.check_refs import PRECHECK_CHECK_REFS
from chipfoundry_cli.main import main


def test_rom_image_check_is_a_known_ref():
    assert "rom_image_check" in PRECHECK_CHECK_REFS


def test_list_checks_shows_rom_image_check():
    result = CliRunner().invoke(main, ["precheck", "--list-checks"])
    assert result.exit_code == 0
    assert "rom_image_check" in result.output
    assert "ROM Image" in result.output
