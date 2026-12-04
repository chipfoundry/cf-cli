"""openram_sram_check is a default-on cf-precheck check and must be a known ref."""

from chipfoundry_cli.check_refs import PRECHECK_CHECK_REFS, PRECHECK_CHECKS


def test_openram_sram_check_is_a_known_ref():
    assert "openram_sram_check" in PRECHECK_CHECK_REFS


def test_openram_sram_check_is_on_by_default():
    entry = next(c for c in PRECHECK_CHECKS if c.ref == "openram_sram_check")
    assert entry.optional is False
