from smonitor.integrations import argdigest, depdigest, molsysmt

# The version module is reached as `from smonitor import _version`, never as
# `import smonitor._version`. The build writes `smonitor/_version.py` and
# `.gitignore` keeps it out of the tree, so ruff's isort resolves that dotted
# path against the filesystem and calls it first-party or third-party depending
# on whether anyone has built. The two import orderings that satisfies are
# mutually exclusive, so `ruff check .` would pass or fail on the build state
# rather than on the source. The `from` form keys on `smonitor`, which is
# always there.


def test_version_module_exposes_version_string():
    from smonitor import _version as version_module

    assert isinstance(version_module.__version__, str)
    assert version_module.__version__


def test_configure_argdigest_delegates_to_smonitor(monkeypatch):
    called = {}

    def fake_configure(**kwargs):
        called["kwargs"] = kwargs
        return "ok-arg"

    monkeypatch.setattr("smonitor.configure", fake_configure)
    out = argdigest.configure_argdigest(profile="qa")
    assert out == "ok-arg"
    assert called["kwargs"]["profile"] == "qa"


def test_configure_depdigest_delegates_to_smonitor(monkeypatch):
    called = {}

    def fake_configure(**kwargs):
        called["kwargs"] = kwargs
        return "ok-dep"

    monkeypatch.setattr("smonitor.configure", fake_configure)
    out = depdigest.configure_depdigest(level="INFO")
    assert out == "ok-dep"
    assert called["kwargs"]["level"] == "INFO"


def test_configure_molsysmt_delegates_to_smonitor(monkeypatch):
    called = {}

    def fake_configure(**kwargs):
        called["kwargs"] = kwargs
        return "ok-msm"

    monkeypatch.setattr("smonitor.configure", fake_configure)
    out = molsysmt.configure_molsysmt(theme="plain")
    assert out == "ok-msm"
    assert called["kwargs"]["theme"] == "plain"


def test_package_version_matches_the_version_module():
    """`smonitor.__version__` reads `_version.py` when the tree has a build.

    The lookup order matters for startup cost, not just correctness: reaching
    for `importlib.metadata` first pulled in `email.message`, `zipfile` and
    `inspect` on every import of the package, and every dependent library paid
    it. The two sources agree in an installed distribution, so preferring the
    cheap one must not change the string anyone reads.
    """
    import smonitor
    from smonitor import _version as version_module

    assert smonitor.__version__ == version_module.__version__


def test_importing_smonitor_does_not_pull_in_importlib_metadata():
    """Guard the startup cost against regressions.

    Asserted in a subprocess because the test session itself has already
    imported plenty; only a clean interpreter shows what `import smonitor`
    actually costs.
    """
    import subprocess
    import sys

    # Asks whether *smonitor* introduced the module, not whether it is loaded:
    # an unrelated .pth in site-packages (editable installs of sibling repos do
    # this) can load it before any of our code runs, and that is not a failure.
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys\n"
            "before = 'importlib.metadata' in sys.modules\n"
            "import smonitor\n"
            "after = 'importlib.metadata' in sys.modules\n"
            "sys.exit(1 if after and not before else 0)\n",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        "importing smonitor pulled in importlib.metadata; "
        "the version lookup should read _version.py first"
    )


def test_importing_smonitor_defers_runtime_and_bundle_helpers():
    import subprocess
    import sys
    from pathlib import Path

    import smonitor

    package_parent = Path(smonitor.__file__).resolve().parent.parent
    result = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            """\
import sys
sys.path.insert(0, sys.argv[1])
before = set(sys.modules)
import smonitor
assert set(smonitor.__all__) <= set(vars(smonitor))
deferred = {"hashlib", "platform", "uuid"}
loaded = (set(sys.modules) - before) & deferred
assert not loaded, sorted(loaded)
manager = smonitor.get_manager()
assert len(manager.get_runtime_identifiers()["run_id"]) == 32
event = manager.emit("WARNING", "first diagnostic", code="TEST-STARTUP")
assert len(event["fingerprint"]) == 16
repeat = manager.emit("WARNING", "another diagnostic", code="TEST-STARTUP")
assert repeat["fingerprint"] == event["fingerprint"]
assert smonitor.collect_bundle()["platform"]["system"]
""",
            str(package_parent),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
