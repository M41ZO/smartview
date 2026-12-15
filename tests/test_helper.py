"""Tests de polkit/smartview-helper et de l'action polkit, sans root."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import ModuleType

import pytest

from smartview.core import smartctl
from smartview.core.models import Disk, SmartError, SmartErrorKind

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / "polkit" / "smartview-helper"
POLICY = ROOT / "polkit" / "org.smartview.read-smart.policy"


def load_helper() -> ModuleType:
    loader = importlib.machinery.SourceFileLoader("smartview_helper", str(HELPER))
    spec = importlib.util.spec_from_loader("smartview_helper", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # pas de polkit/__pycache__ à côté du helper
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


helper = load_helper()


def run_helper(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Exécute le helper comme pkexec le ferait : directement, via son shebang."""
    return subprocess.run([str(HELPER), *args], capture_output=True, text=True, timeout=60,
                          env=env if env is not None else {"PATH": "/usr/bin:/bin"})


# --- Cohérence avec le core ---------------------------------------------------------

def test_whitelist_and_regex_match_core() -> None:
    assert helper.ALLOWED_DEVICE_TYPES == smartctl.ALLOWED_DEVICE_TYPES
    assert helper.DEVICE_PATH_RE.pattern == smartctl.DEVICE_PATH_RE.pattern


def test_scan_arguments_match_core() -> None:
    assert tuple(helper.SCAN_ARGUMENTS) == smartctl.SCAN_ARGUMENTS


def test_helper_is_executable_with_isolated_python() -> None:
    assert HELPER.read_text().splitlines()[0] == "#!/usr/bin/python3 -I"
    assert HELPER.stat().st_mode & stat.S_IXUSR


def test_helper_imports_only_stdlib() -> None:
    imports = [line.split()[1] for line in HELPER.read_text().splitlines()
               if line.startswith(("import ", "from "))]
    assert sorted(imports) == ["os", "re", "stat", "sys"]


# --- Arguments acceptés ----------------------------------------------------------------

@pytest.mark.parametrize("args, expected", [
    (["scan"], ["--scan-open", "--json", "-d", "ata", "-d", "scsi", "-d", "nvme"]),
    (["report", "/dev/sda"], ["-a", "--json", "/dev/sda"]),
    (["report", "/dev/sda", "sat"], ["-a", "--json", "-d", "sat", "/dev/sda"]),
    (["report", "/dev/nvme0", "nvme"], ["-a", "--json", "-d", "nvme", "/dev/nvme0"]),
    (["report", "/dev/sdz", "sat,12"], ["-a", "--json", "-d", "sat,12", "/dev/sdz"]),  # absent
])
def test_accepted_arguments(args: list[str], expected: list[str]) -> None:
    assert helper.build_arguments(args) == expected


# --- Arguments refusés -----------------------------------------------------------------

@pytest.mark.parametrize("args", [
    [],
    ["-h"],
    ["--help"],
    ["scan", "--xall"],
    ["scan", "extra"],
    ["report"],
    ["report", "/dev/sda", "-T", "permissive"],
    ["report", "-d", "sat", "/dev/sda"],
    ["report", "/dev/sda", "-s"],
    ["report", "--", "/dev/sda"],
    ["report", "/dev/sda", "sat", "extra"],
    ["report", "/dev/sda", "megaraid,0"],
    ["report", "/dev/sda", "sat;id"],
    ["report", "/dev/sda1"],
    ["report", "/dev/../etc/shadow"],
    ["report", "/etc/shadow"],
    ["report", "/dev/sda\n"],
    ["report", "/dev/sda;id"],
    ["report", "/dev/null"],
    ["test", "/dev/sda"],
])
def test_refused_arguments(args: list[str]) -> None:
    with pytest.raises(helper.Refused):
        helper.build_arguments(args)


def test_any_dash_argument_is_refused_first() -> None:
    with pytest.raises(helper.Refused, match="argument refusé"):
        helper.build_arguments(["report", "/dev/sda", "-x"])


def test_symlink_or_regular_file_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_lstat(mode: int):  # type: ignore[no-untyped-def]
        return lambda path: os.stat_result((mode, 0, 0, 1, 0, 0, 0, 0, 0, 0))

    for mode in (stat.S_IFLNK | 0o777, stat.S_IFREG | 0o644, stat.S_IFDIR | 0o755):
        monkeypatch.setattr(helper.os, "lstat", fake_lstat(mode))
        with pytest.raises(helper.Refused, match="pas un périphérique"):
            helper.check_device("/dev/sda")
    for mode in (stat.S_IFBLK | 0o660, stat.S_IFCHR | 0o600):
        monkeypatch.setattr(helper.os, "lstat", fake_lstat(mode))
        helper.check_device("/dev/sda")


def test_smartctl_must_be_root_owned(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = tmp_path / "smartctl"
    fake.write_text("")
    fake.chmod(0o755)
    monkeypatch.setattr(helper, "SMARTCTL_CANDIDATES", (str(fake),))
    with pytest.raises(helper.Refused, match="smartctl introuvable"):
        helper.find_smartctl()  # appartient à l'utilisateur, pas à root


# --- Exécution réelle (sans root) -----------------------------------------------------------

def test_refusal_exit_code_and_message() -> None:
    result = run_helper("report", "/dev/sda", "-T", "permissive")
    assert result.returncode == helper.EXIT_REFUSED
    assert result.stdout == ""
    assert result.stderr.startswith(smartctl.HELPER_ERROR_PREFIX)
    with pytest.raises(SmartError) as exc:
        smartctl.parse_report(Disk("/dev/sda", ""), result.stdout, result.returncode, result.stderr)
    assert exc.value.kind is SmartErrorKind.HELPER_REFUSED


def test_missing_smartctl_message_is_recognised_by_core() -> None:
    error = f"{smartctl.HELPER_ERROR_PREFIX} {smartctl.HELPER_SMARTCTL_MISSING} (installez…)"
    with pytest.raises(SmartError) as exc:
        smartctl.parse_report(Disk("/dev/sda", ""), "", helper.EXIT_REFUSED, error)
    assert exc.value.kind is SmartErrorKind.SMARTCTL_MISSING
    assert smartctl.HELPER_SMARTCTL_MISSING in HELPER.read_text()


needs_smartctl = pytest.mark.skipif(
    not any(os.path.exists(p) for p in helper.SMARTCTL_CANDIDATES), reason="smartctl absent")


@needs_smartctl
def test_report_execs_smartctl_with_clean_argv() -> None:
    # Sans root : smartctl répond « Permission denied », ce qui prouve l'exec.
    result = run_helper("report", "/dev/sdz", "sat")
    data = json.loads(result.stdout)
    assert data["smartctl"]["argv"] == ["smartctl", "-a", "--json", "-d", "sat", "/dev/sdz"]
    with pytest.raises(SmartError) as exc:
        smartctl.parse_report(Disk("/dev/sdz", "sat"), result.stdout, result.returncode, "")
    assert exc.value.kind is SmartErrorKind.DEVICE_NOT_FOUND


@needs_smartctl
def test_scan_execs_scan_open() -> None:
    result = run_helper("scan")
    assert result.returncode == 0
    data = json.loads(result.stdout)
    assert data["smartctl"]["argv"] == ["smartctl", *["--scan-open", "--json", "-d", "ata", "-d", "scsi", "-d", "nvme"]]
    smartctl.parse_scan(result.stdout, result.returncode, result.stderr)


def test_isolated_mode_ignores_pythonpath(tmp_path: Path) -> None:
    # Un module « re » piégé dans PYTHONPATH ne doit jamais être importé.
    marker = tmp_path / "pwned"
    (tmp_path / "re.py").write_text(f"open({str(marker)!r}, 'w').close()\n")
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(tmp_path), "PYTHONSTARTUP": str(tmp_path / "re.py")}
    run_helper("report", "/dev/sda", "-x", env=env)
    subprocess.run([str(HELPER), "scan", "--x"], cwd=tmp_path, capture_output=True, env=env, timeout=60)
    assert not marker.exists()


# --- Action polkit -----------------------------------------------------------------------------

def test_policy_action() -> None:
    root = ET.parse(POLICY).getroot()
    actions = root.findall("action")
    assert [a.get("id") for a in actions] == ["org.smartview.read-smart"]
    action = actions[0]
    defaults = {child.tag: child.text for child in action.find("defaults")}  # type: ignore[union-attr]
    assert defaults == {"allow_any": "no", "allow_inactive": "no", "allow_active": "auth_admin_keep"}
    annotations = {a.get("key"): a.text for a in action.findall("annotate")}
    assert annotations == {"org.freedesktop.policykit.exec.path": smartctl.HELPER_PATH}


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash absent")
def test_install_script_syntax_and_root_check() -> None:
    script = ROOT / "polkit" / "smartview-polkit.sh"
    assert subprocess.run(["bash", "-n", str(script)], timeout=30).returncode == 0
    if os.geteuid() != 0:
        result = subprocess.run([str(script), "install"], capture_output=True, text=True, timeout=30)
        assert result.returncode == 1 and "sudo" in result.stderr
