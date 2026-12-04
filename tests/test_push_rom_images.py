"""ROM image files are pushed with the design (SFTP) and refused by modes that cannot send them."""

import json

import click
import pytest
from click.testing import CliRunner

from chipfoundry_cli import main as cli_main
from chipfoundry_cli.main import main
from chipfoundry_cli.utils import collect_project_files, collect_rom_images


def _write(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _design(root, rom_files=()):
    """A digital project: wrapper GDS, user_defines.v, and any rom/ files given."""
    _write(root / "gds" / "user_project_wrapper.gds", b"gds-bytes")
    _write(root / "verilog" / "rtl" / "user_defines.v", b"// defines")
    for name in rom_files:
        _write(root / "rom" / name, b"00\n")


# --- collection ----------------------------------------------------------


def test_no_rom_directory_collects_nothing(tmp_path):
    assert collect_rom_images(str(tmp_path)) == {}


def test_collects_images_and_sidecars_only(tmp_path):
    _design(
        tmp_path,
        [
            "CF_ROM_SYNC.rom",
            "CF_ROM_SYNC.rom.sha256",
            "CF_ROM_SYNC__boot.rom",
            "CF_ROM_SYNC__boot.rom.sha256",
            "notes.txt",
        ],
    )
    (tmp_path / "rom" / "nested").mkdir()
    _write(tmp_path / "rom" / "nested" / "CF_ROM_SYNC__x.rom", b"00\n")

    found = collect_rom_images(str(tmp_path))

    assert sorted(found) == [
        "rom/CF_ROM_SYNC.rom",
        "rom/CF_ROM_SYNC.rom.sha256",
        "rom/CF_ROM_SYNC__boot.rom",
        "rom/CF_ROM_SYNC__boot.rom.sha256",
    ]
    assert found["rom/CF_ROM_SYNC__boot.rom"] == str(tmp_path / "rom" / "CF_ROM_SYNC__boot.rom")


def test_misnamed_image_is_still_collected(tmp_path):
    # Pushed so the platform can report it as unused instead of losing it.
    _design(tmp_path, ["CF_ROM_SYNC_boot.rom"])
    assert "rom/CF_ROM_SYNC_boot.rom" in collect_rom_images(str(tmp_path))


def test_collect_project_files_includes_rom_images(tmp_path):
    _design(tmp_path, ["CF_ROM_SYNC__boot.rom", "CF_ROM_SYNC__boot.rom.sha256"])

    collected = collect_project_files(str(tmp_path))

    assert "rom/CF_ROM_SYNC__boot.rom" in collected
    assert "rom/CF_ROM_SYNC__boot.rom.sha256" in collected
    assert "gds/user_project_wrapper.gds" in collected


def test_collect_project_files_without_roms_is_unchanged(tmp_path):
    _design(tmp_path)
    collected = collect_project_files(str(tmp_path))
    assert sorted(collected) == [
        ".cf/project.json",
        "gds/user_project_wrapper.gds",
        "verilog/rtl/user_defines.v",
    ]


# --- HTTPS and remote carry the images -----------------------------------


def test_https_candidates_include_rom_images(tmp_path):
    from chipfoundry_cli.main import _collect_push_candidates

    _design(tmp_path, ["CF_ROM_SYNC.rom", "CF_ROM_SYNC.rom.sha256", "CF_ROM_SYNC__boot.rom"])
    candidates = _collect_push_candidates(tmp_path)

    rels = {rel: kind for rel, _, _, kind in candidates}
    assert rels["gds/user_project_wrapper.gds"] == "wrapper"
    assert rels["rom/CF_ROM_SYNC.rom"] == "rom"
    assert rels["rom/CF_ROM_SYNC.rom.sha256"] == "rom"
    assert rels["rom/CF_ROM_SYNC__boot.rom"] == "rom"


def test_https_candidates_include_rom_images_on_padframe_projects(tmp_path):
    from chipfoundry_cli.main import _collect_push_candidates

    _write(tmp_path / "gds" / "openframe_project_wrapper.gds", b"gds")
    _write(tmp_path / "rom" / "CF_ROM_SYNC.rom", b"00\n")
    rels = {rel for rel, _, _, _ in _collect_push_candidates(tmp_path)}
    assert "rom/CF_ROM_SYNC.rom" in rels


def test_remote_clean_check_covers_rom_images(tmp_path):
    from chipfoundry_cli.remote_precheck_git import _push_critical_paths

    _design(tmp_path, ["CF_ROM_SYNC.rom", "CF_ROM_SYNC__boot.rom.sha256"])
    critical = _push_critical_paths(tmp_path, tmp_path / ".cf" / "project.json")
    assert "rom/CF_ROM_SYNC.rom" in critical
    assert "rom/CF_ROM_SYNC__boot.rom.sha256" in critical


# --- SFTP upload ---------------------------------------------------------


class _FakeSftp:
    def close(self):
        pass


class _FakeTransport:
    def close(self):
        pass


@pytest.fixture
def sftp_run(monkeypatch, tmp_path):
    """Run a real `cf push` with the network replaced; return the uploads in order."""
    uploads = []

    monkeypatch.setattr(cli_main, "load_user_config", lambda: {"api_key": "k", "sftp_key": None})
    monkeypatch.setattr(cli_main, "_load_project_platform_id", lambda root: "p1")
    monkeypatch.setattr(cli_main, "sftp_connect", lambda **kwargs: (_FakeSftp(), _FakeTransport()))
    monkeypatch.setattr(cli_main, "sftp_ensure_dirs", lambda sftp, path: None)
    monkeypatch.setattr(cli_main, "_api_put", lambda *args, **kwargs: {})

    def record(sftp, local_path, remote_path, force_overwrite=False):
        uploads.append(remote_path)
        return True

    monkeypatch.setattr(cli_main, "upload_with_progress", record)

    key = tmp_path / "id_key"
    key.write_text("not-a-real-key")

    def run(project, *extra):
        result = CliRunner().invoke(
            main,
            [
                "push",
                "--project-root", str(project),
                "--project-name", "demo",
                "--sftp-username", "user1",
                "--sftp-key", str(key),
                *extra,
            ],
        )
        return result, uploads

    return run


def test_sftp_push_sends_rom_images_before_project_json(tmp_path, sftp_run):
    project = tmp_path / "demo"
    _design(project, ["CF_ROM_SYNC.rom", "CF_ROM_SYNC.rom.sha256", "CF_ROM_SYNC__boot.rom"])
    result, uploads = sftp_run(project)

    base = "incoming/projects/demo/"
    assert result.exit_code == 0, result.output
    assert base + "rom/CF_ROM_SYNC.rom" in uploads
    assert base + "rom/CF_ROM_SYNC.rom.sha256" in uploads
    assert base + "rom/CF_ROM_SYNC__boot.rom" in uploads
    assert uploads[-1] == base + ".cf/project.json"


def test_sftp_push_without_roms_sends_no_rom_paths(tmp_path, sftp_run):
    project = tmp_path / "demo"
    _design(project)
    result, uploads = sftp_run(project)

    assert result.exit_code == 0, result.output
    assert not [path for path in uploads if "/rom/" in path]
