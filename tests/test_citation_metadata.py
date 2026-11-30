from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CITATION = ROOT / "CITATION.cff"
RELEASE_PLAN = ROOT / "devtools" / "conda-build" / "release_plan.toml"
RELEASE_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def _scalar(text: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}:\s*[\"']?([^\n\"']+)[\"']?\s*$", text, re.MULTILINE)
    assert match is not None, f"CITATION.cff has no top-level {key!r} field"
    return match.group(1).strip()


def test_citation_metadata_identifies_smonitor() -> None:
    text = CITATION.read_text(encoding="utf-8")

    assert _scalar(text, "cff-version") == "1.2.0"
    assert _scalar(text, "title") == "SMonitor"
    assert _scalar(text, "type") == "software"
    assert _scalar(text, "url") == "https://github.com/uibcdf/smonitor"
    assert _scalar(text, "repository-code") == "https://github.com/uibcdf/smonitor"
    assert _scalar(text, "license") == "MIT"
    assert not re.search(r"^doi:", text, re.MULTILINE)

    assert "https://orcid.org/0000-0003-3375-870X" in text
    assert "https://orcid.org/0000-0003-2812-1499" in text


def _describe_release(root: Path) -> tuple[str, int] | None:
    tags = subprocess.run(
        [
            "git",
            "for-each-ref",
            "--merged=HEAD",
            "--format=%(refname:lstrip=2)%09%(objecttype)%09%(contents:subject)",
            "refs/tags",
        ],
        cwd=root,
        capture_output=True,
        check=False,
        text=True,
    )
    if tags.returncode != 0:
        return None

    exclusions = []
    for row in tags.stdout.splitlines():
        name, kind, subject = row.split("\t", 2)
        # The annotated development tag sets editable build versions while the
        # release plan still owns the citation version.
        if not RELEASE_VERSION.fullmatch(name) or (
            kind == "tag" and subject == f"SMonitor {name} development checkpoint"
        ):
            exclusions.append(f"--exclude={name}")

    describe = subprocess.run(
        ["git", "describe", "--tags", "--long", *exclusions, "HEAD"],
        cwd=root,
        capture_output=True,
        check=False,
        text=True,
    )
    if describe.returncode != 0:
        return None  # Source archives and shallow checkouts can lack release tags.
    version, distance, _ = describe.stdout.strip().split("-", 2)
    return version, int(distance)


def test_citation_version_matches_the_release_tag_or_next_candidate() -> None:
    version = _scalar(CITATION.read_text(encoding="utf-8"), "version")
    assert RELEASE_VERSION.fullmatch(version)

    release = _describe_release(ROOT)
    if release is None:
        return
    tag, distance = release
    if distance == 0:
        assert version == tag
    else:
        assert tuple(map(int, version.split("."))) >= tuple(map(int, tag.split(".")))


def test_citation_git_lookup_preserves_release_tags_around_internal_checkpoints(tmp_path):
    def git(*args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=SMonitor test",
                "-c",
                "user.email=tests@example.invalid",
                "-c",
                "tag.gpgSign=false",
                *args,
            ],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    git("commit", "--allow-empty", "--no-gpg-sign", "-m", "Initial source")
    assert _describe_release(tmp_path) is None
    git("tag", "0.23.0")
    assert _describe_release(tmp_path) == ("0.23.0", 0)

    git("commit", "--allow-empty", "--no-gpg-sign", "-m", "Sentinel checkpoint")
    git("tag", "-a", "0.24.0", "-m", "SMonitor 0.24.0 development checkpoint")
    git("tag", "archive/sentinel")
    assert _describe_release(tmp_path) == ("0.23.0", 1)

    git("commit", "--allow-empty", "--no-gpg-sign", "-m", "Public release candidate")
    assert _describe_release(tmp_path) == ("0.23.0", 2)
    git("tag", "-a", "0.25.0", "-m", "SMonitor 0.25.0")
    assert _describe_release(tmp_path) == ("0.25.0", 0)


def test_citation_version_matches_committed_release_plan() -> None:
    citation_version = _scalar(CITATION.read_text(encoding="utf-8"), "version")
    plan = tomllib.loads(RELEASE_PLAN.read_text(encoding="utf-8"))
    assert citation_version == plan["version"]
