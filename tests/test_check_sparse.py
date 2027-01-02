"""Check the Redball input declarations used by scripts/check-sparse."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check-sparse"
GIT = shutil.which("git") or "/usr/bin/git"

LOADER = importlib.machinery.SourceFileLoader("check_sparse", str(SCRIPT))
SPEC = importlib.util.spec_from_loader("check_sparse", LOADER)
assert SPEC is not None
assert SPEC.loader is not None
cs = importlib.util.module_from_spec(SPEC)
sys.modules["check_sparse"] = cs
LOADER.exec_module(cs)

_CONSUMER_FAIL = 7
_PRODUCER_FAIL = 9
_TWO_WORKSPACES = 2

# One sentinel per gate: a pattern that must always be in that gate's
# sparse set for the gate to work at all.
SENTINELS = {
    "laws": ["flake.nix", "src/**", "tests/**", "design/**"],
    "pytest": ["flake.nix", "src/**", "tests/**"],
    "firmware": ["flake.nix", "firmware/**", "scripts/**"],
    "sim": ["flake.nix", "circuits/lib/**", "scripts/sim-run"],
    "rv32ec": ["flake.nix", "firmware/**", "meson/**"],
    "supervisor": ["flake.nix", "firmware/supervisor/**", "firmware/lib/**"],
}


@pytest.mark.parametrize("gate", sorted(SENTINELS))
def test_sparse_patterns_extract(gate: str) -> None:
    result = subprocess.run(  # noqa: S603 — runs the repo's own script
        [str(SCRIPT), "--list", gate],
        capture_output=True,
        text=True,
        check=True,
    )
    patterns = result.stdout.splitlines()
    assert patterns, f"{gate}: no patterns extracted from redball.toml"
    for line in patterns:
        assert line.strip() == line, f"{gate}: mangled pattern {line!r}"
        assert line, f"{gate}: empty pattern"
        assert not line.startswith("#"), f"{gate}: comment leaked into patterns"
    for sentinel in SENTINELS[gate]:
        assert sentinel in patterns, f"{gate}: {sentinel} missing from {patterns}"


def test_unknown_gate_fails() -> None:
    result = subprocess.run(  # noqa: S603 — runs the repo's own script
        [str(SCRIPT), "--list", "missing-gate"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "unknown gate" in result.stderr


def test_heavy_modules_have_one_reproducible_stage() -> None:
    """Each sparse pack collects only its own heavy test modules."""
    pipeline = tomllib.loads((REPO / "redball.toml").read_text())
    modules = {
        path.relative_to(REPO).as_posix(): path
        for path in (REPO / "tests").rglob("test_*.py")
    }
    marked = {
        name
        for name, path in modules.items()
        if re.search(r"\bpytest\.mark\.heavy\b", path.read_text())
    }
    owners: dict[str, str] = {}
    for name, stage in pipeline.items():
        if not name.startswith("pytest-"):
            continue
        command = "nix develop -c "
        if name == "pytest-route-efuse":
            command += "env OPARROY_EFUSE_BOARDS=build/efuse "
        assert stage["command"] == command + "scripts/ci-pytest pytest-heavy"
        assert stage["reproducible"] is True
        assert stage["labels"] == "nix"
        assert "outputs" not in stage
        selected = cs.filter_source(list(modules), stage["source"])
        assert selected, name
        for module in selected:
            assert module not in owners, (module, owners[module], name)
            owners[module] = name
    assert set(owners) == marked


def test_efuse_artifact_boundary() -> None:
    pipeline = tomllib.loads((REPO / "redball.toml").read_text())
    producer = pipeline["efuse-boards"]
    verify = pipeline["pytest-route-efuse"]
    assert producer["reproducible"] is True
    assert producer["labels"] == "nix && aarch64"
    assert verify["inputs"] == ["source", "efuse-projects"]
    output = producer["outputs"]["efuse-projects"]
    for variant in ("standard", "delayed"):
        root = f"build/efuse/{variant}/"
        files = [
            root + name
            for name in (
                "ac-efuse.kicad_pcb",
                "ac-efuse.kicad_pro",
                "ac-efuse.json",
                "x035_program.hpp",
                "x035_scan.hpp",
                "fp-lib-table",
                "footprints/Lib.pretty/Pad.kicad_mod",
            )
        ]
        assert (
            cs.filter_source([*files, root + "ac-efuse.kicad_prl"], [output]) == files
        )
    checks = [
        "tests/test_x035_efuse_route.py",
        "boards/ci/emc.py",
        "boards/ci/scan_delay.py",
        "firmware/supervisor/x035_scan.hpp",
    ]
    routes = [
        "boards/ci/oparroy-ci.kicad_pro",
        "boards/ci/x035_efuse_route.py",
        "boards/ci/x035_delay_route.py",
        "boards/ci/candidates/x035-delay.txt",
    ]
    for stage, expected in ((producer, routes), (verify, checks)):
        assert cs.filter_source(checks + routes, stage["source"]) == expected


def test_benches_have_distinct_stages() -> None:
    """Each Meson deck expands once, including repeated watchdog case names."""
    pipeline = tomllib.loads((REPO / "redball.toml").read_text())
    decks = set(REPO.glob("circuits/*/tb_*.cir"))
    # The status LED deck needs a DUT emitted by test_status_leds.py.
    decks.remove(REPO / "circuits/status-leds/tb_status_leds.cir")
    expanded = {}
    for name, stage in pipeline.items():
        if name.startswith("sim-"):
            matches = list(REPO.glob(stage["foreach"]))
            assert matches, name
            for deck in matches:
                key = (name, deck.name)
                assert key not in expanded
                assert f"circuits/{deck.parent.name}/**" in stage["source"]
                expanded[key] = deck
    assert len(expanded) == len(decks)
    assert set(expanded.values()) == decks


GLOB_VECTORS = [
    ("**", ["a.txt", "src/a/b.c", ".env", ".github/ci.yml"], []),
    ("*.py", ["top.py", "src/x.py", ".hidden.py"], ["x.pyc", "src/x.pyc", "py"]),
    ("src/*.py", ["src/x.py", "src/sub/x.py"], ["other/x.py", "srcx.py"]),
    ("src", ["src"], ["src/a.py", "srcx", "a/src"]),
    ("/src/**", [], ["src/a.py"]),
    ("!foo", ["!foo"], ["foo", "!foobar"]),
    ("**/foo.py", ["foo.py", "x/foo.py", "x/y/foo.py"], ["foo.pyc", "x/foopy"]),
    ("foo/**", ["foo/bar", "foo/a/b.py"], ["foo", "foobar/x.py", "other/foo/a"]),
    ("a/**/b", ["a/b", "a/x/b", "a/x/y/b"], ["a/x/y/c", "ab", "x/a/b"]),
    ("a**b", ["axb", "a/x/b", "a/b/c/b"], ["axc", "xb"]),
    ("**x", ["x", "foo/x"], ["xy"]),
    ("{a,b}.txt", ["a.txt", "b.txt"], ["c.txt", "{a,b}.txt"]),
    ("src/{a,b}/*.erl", ["src/a/m.erl", "src/b/sub/m.erl"], ["src/c/m.erl"]),
    ("{a,{b,c}}", ["a", "b", "c"], ["d"]),
    ("foo{,.txt}", ["foo.txt"], ["foo"]),
    ("{,a}x", ["ax"], ["x"]),
    ("{,}x", ["x"], ["", "y"]),
    ("a/**/b{c,d}", ["a/bc", "a/x/bd"], ["a/b", "a/x/be"]),
    ("test_?.sh", ["test_1.sh", "test_/.sh"], ["test_12.sh", "test_.sh"]),
    ("test_[0-9].sh", ["test_4.sh"], ["test_x.sh", "test_12.sh"]),
    ("test_[!0-9].sh", ["test_a.sh", "test_!.sh"], ["test_4.sh"]),
    ("[^a]", ["^", "a"], ["b"]),
    ("a.txt", ["a.txt"], ["aXtxt"]),
    ("a\\*b", ["a*b"], ["axxb"]),
    ("a\\?b", ["a?b"], ["acb"]),
    ("{a\\,b,c}", ["a,b", "c"], ["a", "b"]),
    ("src/*", ["src/.hidden", "src/.env"], []),
]


@pytest.mark.parametrize(
    ("pattern", "yes", "no"),
    GLOB_VECTORS,
    ids=[row[0] for row in GLOB_VECTORS],
)
def test_source_glob_semantics(pattern: str, yes: list[str], no: list[str]) -> None:
    regex = cs.compile_source_glob(pattern)
    for path in yes:
        assert regex.fullmatch(path) is not None, f"{pattern!r} should match {path!r}"
    for path in no:
        assert regex.fullmatch(path) is None, f"{pattern!r} must not match {path!r}"
    assert cs.filter_source(yes + no, [pattern]) == [p for p in yes + no if p in yes]


@pytest.mark.parametrize(
    "pattern", ["", "{a,b", "a,b}", "[ab", "trailing\\", "unopened}x"]
)
def test_source_glob_invalid(pattern: str) -> None:
    with pytest.raises(ValueError, match="glob"):
        cs.compile_source_glob(pattern)


@pytest.mark.parametrize(
    ("pattern", "files", "expected"),
    [
        ("a/*.cir", ["a/b.cir", "a/x/b.cir", "c/b.cir"], ["a/b.cir"]),
        ("a/tb_?.cir", ["a/tb_?.cir", "a/tb_1.cir"], ["a/tb_?.cir"]),
        ("a/[ab].cir", ["a/[ab].cir", "a/a.cir"], ["a/[ab].cir"]),
        ("**", ["foo", "a/b", ".hidden"], ["foo", ".hidden"]),
        ("a/**/b", ["a/b", "a/x/b", "a/x/y/b"], ["a/x/b"]),
        ("a/*/*", ["a/b/c", "a/b/c/d"], ["a/b/c"]),
        ("!foo/*", ["!foo/x", "foo/x"], ["!foo/x"]),
    ],
)
def test_foreach_segment_semantics(
    pattern: str, files: list[str], expected: list[str]
) -> None:
    assert cs.match_foreach(pattern, files) == expected


def _entries(*rows: tuple[str, str, str]) -> list[Any]:
    return [cs.TreeEntry(p, m, k) for p, m, k in rows]


def test_select_source_paths_defaults_and_gitlinks() -> None:
    tree_blobs = _entries(("src/a.c", "100644", "blob"), ("link", "120000", "blob"))
    assert cs.select_source_paths({}, tree_blobs) == ["src/a.c", "link"]
    assert cs.select_source_paths({"source": []}, tree_blobs) == [
        "src/a.c",
        "link",
    ]
    assert cs.select_source_paths({"source": ["nope/**"]}, tree_blobs) == []
    assert (
        cs.select_source_paths(
            {"source": ["**"], "inputs": ["artifact-only"]}, tree_blobs
        )
        == []
    )
    tree_with_gitlink = [
        *tree_blobs,
        *_entries(("submod", "160000", "commit")),
    ]
    assert cs.select_source_paths({"source": ["link"]}, tree_with_gitlink) == ["link"]
    with pytest.raises(ValueError, match="gitlink"):
        cs.select_source_paths({"source": ["submod"]}, tree_with_gitlink)
    with pytest.raises(ValueError, match="gitlink"):
        cs.select_source_paths({}, tree_with_gitlink)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(  # noqa: S603 — fixed git binary with test-controlled args
        [
            GIT,
            "-C",
            str(repo),
            "-c",
            "commit.gpgsign=false",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _commit_files(repo: Path, files: dict[str, str], message: str) -> str:
    for rel, content in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def tiny_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    return repo


def _main_run(monkeypatch: pytest.MonkeyPatch, repo: Path, argv: list[str]) -> None:
    monkeypatch.setattr(cs, "ROOT", repo)
    monkeypatch.setattr(sys, "argv", ["check-sparse", *argv])
    cs.main()


def _printed_dirs(stdout: str) -> list[Path]:
    dirs: list[Path] = []
    for line in stdout.splitlines():
        if line.startswith("producer ") and " in " in line:
            dirs.append(Path(line.split(" in ", 1)[1].strip()))
        elif line.startswith("/"):
            dirs.append(Path(line.split()[0]))
    return dirs


def test_empty_source_exports_nothing(tiny_repo: Path, tmp_path: Path) -> None:
    sha = _commit_files(tiny_repo, {"a.txt": "tracked\n"}, "c1")
    dest = tmp_path / "dest"
    dest.mkdir()
    cs.export_source(tiny_repo, sha, [], dest)
    assert list(dest.iterdir()) == []
    cs.export_source(tiny_repo, sha, ["a.txt"], dest)
    assert (dest / "a.txt").read_text() == "tracked\n"


def test_rehearser_foreach_uses_full_commit_tree(tmp_path: Path) -> None:
    tree = _entries(
        ("src/a.py", "100644", "blob"),
        ("circuits/fam/tb_one.cir", "100644", "blob"),
    )
    stage = {
        "source": ["src/**"],
        "foreach": "circuits/*/tb_*.cir",
        "command": "true",
    }
    rehearser = cs.Rehearser({"s": stage}, "0" * 40, tmp_path, tree)
    assert rehearser.stage_paths(stage) == ["src/a.py"]
    assert rehearser.matches_for(stage) == ["circuits/fam/tb_one.cir"]


def test_commit_revision_and_working_toml(
    tiny_repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sha1 = _commit_files(tiny_repo, {"a.txt": "v1\n", "keep.txt": "present\n"}, "first")
    _git(tiny_repo, "rm", "-q", "keep.txt")
    _commit_files(tiny_repo, {"a.txt": "v2\n"}, "second removes keep")
    out_file = tmp_path / "seen.txt"
    (tiny_repo / "redball.toml").write_text(
        "[probe]\n"
        'source = ["a.txt", "keep.txt"]\n'
        "command = '''\n"
        "set -e\n"
        "git_test=$(test -e .git && echo git || echo nogit)\n"
        f"cat a.txt keep.txt > {out_file}\n"
        f"printf '%s\\n' \"$git_test\" >> {out_file}\n"
        "'''\n"
    )
    _main_run(monkeypatch, tiny_repo, ["--commit", sha1, "probe"])
    assert out_file.read_text() == "v1\npresent\nnogit\n"
    capsys.readouterr()

    with pytest.raises(SystemExit) as at_head:
        _main_run(monkeypatch, tiny_repo, ["probe"])
    assert at_head.value.code != 0
    capsys.readouterr()

    with pytest.raises(SystemExit) as bad_rev:
        _main_run(monkeypatch, tiny_repo, ["--commit", "no-such-rev", "probe"])
    assert bad_rev.value.code != 0
    capsys.readouterr()


def test_working_tree_not_leaked_negative_control(
    tiny_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _commit_files(
        tiny_repo,
        {"kept.txt": "data\n", "excluded.txt": "secret\n"},
        "seed",
    )
    (tiny_repo / "kept.txt").write_text("dirty-working-tree\n")
    (tiny_repo / "redball.toml").write_text(
        '[probe]\nsource = ["kept.txt"]\n'
        'command = "grep -q secret excluded.txt && grep -qx data kept.txt"\n'
    )
    with pytest.raises(SystemExit) as failed:
        _main_run(monkeypatch, tiny_repo, ["probe"])
    assert failed.value.code != 0
    works = _printed_dirs(capsys.readouterr().out)
    assert works
    assert all(not w.exists() for w in works)

    (tiny_repo / "redball.toml").write_text(
        '[probe]\nsource = ["kept.txt", "excluded.txt"]\n'
        'command = "grep -q secret excluded.txt && grep -qx data kept.txt"\n'
    )
    _main_run(monkeypatch, tiny_repo, ["probe"])


def test_global_substitution_and_override(
    tiny_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _commit_files(tiny_repo, {"circuits/fam/tb_a.cir": "* deck\n"}, "deck")
    out1 = tmp_path / "brace.txt"
    out2 = tmp_path / "override.txt"
    (tiny_repo / "redball.toml").write_text(
        "[sim-fam]\n"
        'source = ["circuits/fam/**"]\n'
        'foreach = "circuits/*/tb_*.cir"\n'
        "command = '''\n"
        f"printf -- '--case={{}} {{}}' > {out1}\n"
        "'''\n"
    )
    _main_run(monkeypatch, tiny_repo, ["sim"])
    assert out1.read_text() == ("--case=circuits/fam/tb_a.cir circuits/fam/tb_a.cir")
    _main_run(
        monkeypatch,
        tiny_repo,
        ["sim-fam", "--", "bash", "-c", f"printf '%s' '{{}}-{{}}' > {out2}"],
    )
    assert out2.read_text() == "circuits/fam/tb_a.cir-circuits/fam/tb_a.cir"


def test_artifact_inputs_overlay_exec_and_cleanup(
    tiny_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _commit_files(
        tiny_repo,
        {"overlap.txt": "from-source\n", "src_seed.txt": "seed-content"},
        "seed",
    )
    (tiny_repo / "redball.toml").write_text(
        "[builder]\n"
        "command = '''\n"
        "set -e\n"
        "mkdir -p images\n"
        "cp src_seed.txt images/seed.bin\n"
        "printf '#!/bin/sh\\necho exec-ok\\n' > images/tool.sh\n"
        "chmod 755 images/tool.sh\n"
        "printf from-artifact > overlap.txt\n"
        "printf noise > stray.txt\n"
        "'''\n"
        'source = ["src_seed.txt"]\n'
        'inputs = ["source"]\n'
        "[builder.outputs]\n"
        'bundle = "images/**"\n'
        "[consumer]\n"
        "command = '''\n"
        "set -e\n"
        "test -x images/tool.sh\n"
        "./images/tool.sh | grep -q exec-ok\n"
        'test "$(cat images/seed.bin)" = seed-content\n'
        'test "$(cat overlap.txt)" = from-source\n'
        "test ! -e stray.txt\n"
        "'''\n"
        'source = ["overlap.txt"]\n'
        'inputs = ["source", "bundle"]\n'
    )
    _main_run(monkeypatch, tiny_repo, ["consumer"])
    works = _printed_dirs(capsys.readouterr().out)
    assert len(works) == _TWO_WORKSPACES
    assert all(not w.exists() for w in works)


def test_artifact_failure_cleans_dirs_and_preserves_exit_code(
    tiny_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _commit_files(tiny_repo, {"a.txt": "a\n"}, "seed")
    (tiny_repo / "redball.toml").write_text(
        "[builder]\n"
        'command = "mkdir -p images && touch images/x"\n'
        "[builder.outputs]\n"
        'bundle = "images/**"\n'
        "[consumer]\n"
        f'command = "exit {_CONSUMER_FAIL}"\n'
        'inputs = ["source", "bundle"]\n'
        'source = ["a.txt"]\n'
    )
    with pytest.raises(SystemExit) as failed:
        _main_run(monkeypatch, tiny_repo, ["consumer"])
    assert failed.value.code == _CONSUMER_FAIL
    works = _printed_dirs(capsys.readouterr().out)
    assert len(works) == _TWO_WORKSPACES
    assert all(not w.exists() for w in works)

    (tiny_repo / "redball.toml").write_text(
        "[builder]\n"
        f'command = "exit {_PRODUCER_FAIL}"\n'
        "[builder.outputs]\n"
        'bundle = "images/**"\n'
        "[consumer]\n"
        'command = "true"\n'
        'inputs = ["source", "bundle"]\n'
    )
    with pytest.raises(SystemExit) as prod_failed:
        _main_run(monkeypatch, tiny_repo, ["consumer"])
    assert prod_failed.value.code == _PRODUCER_FAIL
    prod_works = _printed_dirs(capsys.readouterr().out)
    assert prod_works
    assert all(not w.exists() for w in prod_works)


def test_producer_token_resolution_cycle_and_cache(tmp_path: Path) -> None:
    config: dict[str, Any] = {
        "p1": {"command": "true", "outputs": {"tok": "out/**"}},
        "p2": {"command": "true", "outputs": {"tok": "other/**"}},
        "stage-in": {"command": "true", "group": "grp"},
    }
    assert cs.resolve_producer("tok", config)[0] == "p1"
    with pytest.raises(ValueError, match="unsupported input"):
        cs.resolve_producer("missing", config)
    with pytest.raises(ValueError, match="unsupported input"):
        cs.resolve_producer("p1", config)
    with pytest.raises(ValueError, match="unsupported input"):
        cs.resolve_producer("grp", config, frozenset({"grp"}))

    cyc_config: dict[str, Any] = {
        "a": {
            "command": "true",
            "inputs": ["tb"],
            "outputs": {"ta": "out/**"},
        },
        "b": {
            "command": "true",
            "inputs": ["ta"],
            "outputs": {"tb": "out/**"},
        },
        "self": {
            "command": "true",
            "inputs": ["self-tok"],
            "outputs": {"self-tok": "out/**"},
        },
    }
    rehearser = cs.Rehearser(cyc_config, "0" * 40, tmp_path, [])
    with pytest.raises(ValueError, match="cycle"):
        rehearser.producer_outputs("ta")
    assert rehearser.active_tokens == []
    with pytest.raises(ValueError, match="cycle"):
        rehearser.producer_outputs("self-tok")
    assert rehearser.active_tokens == []

    cached = {"out/a": (b"cached", 0o644)}
    rehearser.outputs_cache["tok"] = cached
    assert rehearser.producer_outputs("tok") is cached


def test_empty_pack_allowed_but_vacuous_runs_fail(
    tiny_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _commit_files(tiny_repo, {"circuits/fam/tb_a.cir": "x\n"}, "seed")
    (tiny_repo / "redball.toml").write_text(
        "[empty-src]\n"
        'source = ["does-not-exist/**"]\n'
        "command = '''\n"
        'test -z "$(ls -A)"\n'
        "'''\n"
        "[empty-foreach]\n"
        'source = ["circuits/**"]\n'
        'foreach = "circuits/*/tb_missing.cir"\n'
        'command = "true"\n'
        "[sim-one]\n"
        'source = ["circuits/**"]\n'
        'foreach = "circuits/*/tb_*.cir"\n'
        'command = "true"\n'
    )
    _main_run(monkeypatch, tiny_repo, ["empty-src"])
    capsys.readouterr()

    with pytest.raises(SystemExit) as empty_fe:
        _main_run(monkeypatch, tiny_repo, ["empty-foreach"])
    assert empty_fe.value.code != 0
    assert "nothing ran" in capsys.readouterr().err

    with pytest.raises(SystemExit) as bad_bench:
        _main_run(monkeypatch, tiny_repo, ["sim", "no-such-bench"])
    assert bad_bench.value.code != 0
    assert "nothing ran" in capsys.readouterr().err

    _main_run(monkeypatch, tiny_repo, ["sim", "fam-tb_a"])


def test_review_artifact_boundary() -> None:
    pipeline = tomllib.loads((REPO / "redball.toml").read_text())
    producer = pipeline["review-reports"]
    verify = pipeline["review-pages"]
    assert producer["reproducible"] is True
    assert verify["inputs"] == ["source", "circuit-reports"]
    files = ["index.html", "node.html", "ci.html", "watchdog.svg"]
    outputs = [f"build/review/{name}" for name in files]
    published = [f"docs/review/{name}" for name in files]
    inputs = [
        "scripts/review-reports",
        "scripts/review-index.html",
        "src/oparroy/dsl/block.html",
        "design/watchdog_chargepump.py",
    ]
    candidates = inputs + published + outputs + ["build/review/unrelated.html"]
    assert cs.filter_source(candidates, producer["source"]) == inputs
    assert cs.filter_source(candidates, verify["source"]) == published
    pattern = producer["outputs"]["circuit-reports"]
    assert cs.filter_source(candidates, [pattern]) == outputs


def test_review_pages_compare_exact_tree(tmp_path: Path) -> None:
    pipeline = tomllib.loads((REPO / "redball.toml").read_text())
    command = shlex.split(pipeline["review-pages"]["command"])

    def matches() -> bool:
        result = subprocess.run(command, cwd=tmp_path, check=False)  # noqa: S603
        return result.returncode == 0

    built = tmp_path / "build/review"
    pages = tmp_path / "docs/review"
    for root in (built, pages):
        root.mkdir(parents=True)
        (root / "node.html").write_bytes(b"fresh\n")
    assert matches()
    (pages / "node.html").write_bytes(b"stale\n")
    assert not matches()
    (pages / "node.html").unlink()
    assert not matches()
    (pages / "node.html").write_bytes(b"fresh\n")
    (pages / "retired.html").touch()
    assert not matches()
