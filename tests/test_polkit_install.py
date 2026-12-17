"""Règle polkit de groupe et script d'installation, testés sans toucher au système.

- La règle est exécutée par Node.js avec un faux objet « polkit ».
- Le script est lancé pour de vrai dans un espace de noms utilisateur
  (unshare -r : root simulé) avec SMARTVIEW_DESTDIR pointant vers une
  arborescence temporaire (groupadd/groupdel --prefix).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "polkit" / "50-smartview.rules"
SCRIPT = ROOT / "polkit" / "smartview-polkit.sh"

# --- Règle polkit -------------------------------------------------------------------------

NODE = shutil.which("node")

HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const rules = [];
const ctx = {polkit: {Result: {YES: "yes", NO: "no"}, addRule: f => rules.push(f)}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify({
  count: rules.length,
  results: cases.map(c => {
    const r = rules[0]({id: c.id}, {local: c.local, active: c.active,
                                    isInGroup: g => c.groups.includes(g)});
    return r === undefined ? null : r;
  }),
}));
"""


def evaluate(*cases: dict[str, object]) -> list[str | None]:
    assert NODE is not None
    out = subprocess.run([NODE, "-e", HARNESS, str(RULES), json.dumps(list(cases))],
                         capture_output=True, text=True, timeout=30, check=True).stdout
    data = json.loads(out)
    assert data["count"] == 1
    return data["results"]


def case(id_: str = "org.smartview.read-smart", local: bool = True, active: bool = True,
         groups: tuple[str, ...] = ("smartview",)) -> dict[str, object]:
    return {"id": id_, "local": local, "active": active, "groups": list(groups)}


@pytest.mark.skipif(NODE is None, reason="Node.js absent")
def test_rule_allows_only_local_active_members() -> None:
    assert evaluate(case()) == ["yes"]


@pytest.mark.skipif(NODE is None, reason="Node.js absent")
@pytest.mark.parametrize("variant", [
    case(id_="org.freedesktop.policykit.exec"),       # pkexec générique (pkexec bash…)
    case(id_="org.smartview.read-smart.extra"),       # comparaison exacte
    case(id_="org.smartview"),
    case(id_="ORG.SMARTVIEW.READ-SMART"),
    case(local=False),                                # session distante (ssh)
    case(active=False),                               # session inactive
    case(groups=("disk", "sudo")),                    # pas dans le groupe dédié
    case(groups=()),
])
def test_rule_does_not_handle_anything_else(variant: dict[str, object]) -> None:
    assert evaluate(variant) == [None]  # NOT_HANDLED : règles habituelles


def test_rule_source_is_strict() -> None:
    text = RULES.read_text()
    assert 'action.id == "org.smartview.read-smart"' in text
    assert "subject.local && subject.active" in text
    assert 'subject.isInGroup("smartview")' in text
    assert '"disk"' not in text
    assert text.count("polkit.Result.YES") == 1


# --- Script d'installation (root simulé) ---------------------------------------------------------

def userns_available() -> bool:
    """unshare -r utilisable, et groupadd/groupdel --prefix fonctionnels.

    Le second point se vérifie pour de vrai : sur Ubuntu 22.04 (shadow 4.8),
    « groupdel --prefix » plante (erreur de segmentation). Cette option ne sert
    qu'à ces tests ; le script réel appelle groupdel sans elle.
    """
    if shutil.which("unshare") is None or shutil.which("groupadd") is None:
        return False
    if subprocess.run(["unshare", "-r", "true"], capture_output=True).returncode != 0:
        return False
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        etc = Path(tmp) / "etc"
        etc.mkdir()
        (etc / "group").write_text("root:x:0:\n")
        (etc / "gshadow").write_text("root:*::\n")
        if Path("/etc/login.defs").exists():
            shutil.copy("/etc/login.defs", etc / "login.defs")
        probe = (f"groupadd --prefix {tmp} --system sondetest && "
                 f"groupdel --prefix {tmp} sondetest")
        return subprocess.run(["unshare", "-r", "sh", "-c", probe], capture_output=True,
                              timeout=30).returncode == 0


needs_userns = pytest.mark.skipif(
    not userns_available(),
    reason="unshare -r ou groupadd/groupdel --prefix indisponibles sur cette machine")


@pytest.fixture
def destdir(tmp_path: Path) -> Path:
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "group").write_text("root:x:0:\nusers:x:100:\n")
    (etc / "gshadow").write_text("root:*::\nusers:*::\n")
    if Path("/etc/login.defs").exists():
        shutil.copy("/etc/login.defs", etc / "login.defs")
    return tmp_path


def run(destdir: Path, *args: str, package_owned: bool = False) -> subprocess.CompletedProcess[str]:
    """Lance le script en root simulé, avec un faux dpkg-query contrôlé par le test
    (le résultat ne dépend donc pas des paquets installés sur la machine)."""
    fake_bin = destdir / "fake-bin"
    fake_bin.mkdir(exist_ok=True)
    fake = fake_bin / "dpkg-query"
    fake.write_text(f"#!/bin/sh\nexit {0 if package_owned else 1}\n")
    fake.chmod(0o755)
    env = {**os.environ, "SMARTVIEW_DESTDIR": str(destdir),
           "PATH": f"{fake_bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
    return subprocess.run(["unshare", "-r", str(SCRIPT), *args], capture_output=True,
                          text=True, env=env, timeout=60)


def group_lines(destdir: Path) -> list[str]:
    return [line for line in (destdir / "etc" / "group").read_text().splitlines()
            if line.startswith("smartview:")]


HELPER = "usr/libexec/smartview/smartview-helper"
POLICY = "usr/share/polkit-1/actions/org.smartview.read-smart.policy"
RULE = "etc/polkit-1/rules.d/50-smartview.rules"


@needs_userns
def test_default_install_has_no_group_rule(destdir: Path) -> None:
    result = run(destdir, "install")
    assert result.returncode == 0, result.stderr
    assert (destdir / HELPER).is_file() and (destdir / POLICY).is_file()
    assert oct((destdir / HELPER).stat().st_mode & 0o7777) == "0o755"
    assert not (destdir / RULE).exists()
    assert group_lines(destdir) == []


@needs_userns
def test_group_install_is_idempotent(destdir: Path) -> None:
    for _ in range(2):
        result = run(destdir, "install", "--group")
        assert result.returncode == 0, result.stderr
    assert len(group_lines(destdir)) == 1
    assert (destdir / RULE).read_text() == RULES.read_text()
    assert oct((destdir / RULE).stat().st_mode & 0o7777) == "0o644"
    assert "sans mot de passe" in result.stdout.lower()
    assert "usermod -aG smartview" in result.stdout
    assert "reconnectez-vous" in result.stdout


@needs_userns
def test_uninstall_removes_rule_and_group_and_is_idempotent(destdir: Path) -> None:
    run(destdir, "install", "--group")
    for _ in range(2):
        result = run(destdir, "uninstall")
        assert result.returncode == 0, result.stderr
    for path in (HELPER, POLICY, RULE):
        assert not (destdir / path).exists()
    assert not (destdir / "usr/libexec/smartview").exists()
    assert group_lines(destdir) == []
    assert (destdir / "etc" / "group").read_text().startswith("root:x:0:")  # le reste intact


@needs_userns
def test_unknown_option_is_refused(destdir: Path) -> None:
    result = run(destdir, "install", "--grup")
    assert result.returncode == 1 and "usage" in result.stderr
    assert not (destdir / HELPER).exists()


def test_status_works_without_root() -> None:
    result = subprocess.run([str(SCRIPT), "status"], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "groupe smartview" in result.stdout



@needs_userns
def test_package_owned_files_are_left_alone(destdir: Path) -> None:
    # Paquet Debian installé : le script ne gère que le groupe et la règle.
    result = run(destdir, "install", "--group", package_owned=True)
    assert result.returncode == 0, result.stderr
    assert "fournis par le paquet" in result.stdout
    assert not (destdir / HELPER).exists() and not (destdir / POLICY).exists()
    assert (destdir / RULE).is_file() and len(group_lines(destdir)) == 1

    # Fichiers « du paquet » présents : uninstall ne doit pas les supprimer.
    for path in (HELPER, POLICY):
        (destdir / path).parent.mkdir(parents=True, exist_ok=True)
        (destdir / path).write_text("fichier du paquet")
    result = run(destdir, "uninstall", package_owned=True)
    assert result.returncode == 0, result.stderr
    assert "apt remove smartview" in result.stdout
    assert (destdir / HELPER).exists() and (destdir / POLICY).exists()
    assert not (destdir / RULE).exists() and group_lines(destdir) == []
