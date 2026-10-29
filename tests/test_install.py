"""Runs the installers against temporary folders. Adobe settings are never touched."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "cep-panel"
WINDOWS = sys.platform == "win32"
INSTALLED = Path("com.voxfix.pr", "CSXS", "manifest.xml")


def install(folder, *flags):
    if WINDOWS:
        names = {"--copy": "-Copy", "--uninstall": "-Uninstall", "--dry-run": "-WhatIf"}
        command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
        command += [str(ROOT / "scripts" / "install_cep.ps1"), "-ExtensionsDir", str(folder)]
        command += [names[f] for f in flags]
        if "--dry-run" not in flags:
            command.append("-SkipDebugMode")
        env = None
    else:
        command = ["bash", str(ROOT / "scripts" / "install_cep.sh"), *flags]
        env = {**os.environ, "VOXFIX_EXTENSIONS_DIR": str(folder)}
    return subprocess.run(command, capture_output=True, text=True, env=env)


# On macOS the shell script also writes Adobe preferences, which a test run must not do.
pytestmark = pytest.mark.skipif(sys.platform == "darwin", reason="would change Adobe settings")


@pytest.mark.parametrize("flags", [[], ["--copy"]])
def test_install_reinstall_and_uninstall(tmp_path, flags):
    folder = tmp_path / "CEP" / "extensions"
    for _ in range(2):
        done = install(folder, *flags)
        assert done.returncode == 0, done.stderr
        assert (folder / INSTALLED).read_bytes() == (SOURCE / "CSXS" / "manifest.xml").read_bytes()
    done = install(folder, "--uninstall")
    assert done.returncode == 0, done.stderr
    assert list(folder.iterdir()) == []
    assert (SOURCE / "CSXS" / "manifest.xml").is_file()


def test_foreign_folder_is_not_deleted(tmp_path):
    other = tmp_path / "com.voxfix.pr" / "notes.txt"
    other.parent.mkdir()
    other.write_text("keep me")
    done = install(tmp_path)
    assert done.returncode != 0
    assert "isnotVoxFix" in "".join(done.stderr.split())  # PowerShell wraps mid-word
    assert other.read_text() == "keep me"


@pytest.mark.skipif(not WINDOWS, reason="PowerShell dry run")
def test_dry_run_plans_debug_mode_for_both_cep_versions(tmp_path):
    done = install(tmp_path, "--dry-run")
    assert done.returncode == 0, done.stderr
    assert "CSXS.11" in done.stdout and "CSXS.12" in done.stdout
    assert list(tmp_path.iterdir()) == []
