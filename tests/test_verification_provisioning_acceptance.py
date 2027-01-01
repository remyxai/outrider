"""REAL provisioning acceptance on the frozen RSIF verification environment.

Not a mock: creates a virtualenv, installs the frozen pinned environment
through the actual provisioning code path, and verifies the resulting
environment — installed versions equal the pins, imports ready, oracle
readiness (the pinned reference's public API fits a synthetic probe).
No coding agent is invoked anywhere.

Opt-in (network + several minutes):
    RUN_PROVISIONING_ACCEPTANCE=1 python -m pytest \
        tests/test_verification_provisioning_acceptance.py -q -s

Run with: pytest tests/test_verification_provisioning_acceptance.py -q
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import run  # noqa: E402

pytestmark = pytest.mark.skipif(
    not os.environ.get("RUN_PROVISIONING_ACCEPTANCE"),
    reason="real provisioning acceptance: venv + network installs, "
           "several minutes; opt in with RUN_PROVISIONING_ACCEPTANCE=1")

RSIF_COMMIT = "ed43627d2eea4596c4facf7569ba70cf37247097"
# The frozen verification environment (oracle spec), in the approved
# immutable form. scikit-learn carries an explicit import name because the
# distribution name differs from its module.
FROZEN = f"""\
numpy==1.26.4
scikit-learn==1.7.2  # import: sklearn
scipy==1.15.3
fastdtw==0.3.4
dtaidistance==2.5.1
pandas==2.3.3
pytest==9.2.0
# The distribution name is random-similarity-isolation-forest; the
# import name is rsif — pip rejects #egg= values that mismatch the
# distribution metadata, so the module gets the explicit override.
git+https://github.com/SebChw/RSIF@{RSIF_COMMIT}#egg=random-similarity-isolation-forest  # import: rsif
"""

PINNED_VERSIONS = {
    "numpy": "1.26.4", "scikit-learn": "1.7.2", "scipy": "1.15.3",
    "fastdtw": "0.3.4", "dtaidistance": "2.5.1", "pandas": "2.3.3",
    "pytest": "9.2.0",
}


def test_frozen_rsif_environment_provisions_and_verifies(tmp_path, monkeypatch):
    spec = tmp_path / "verification-requirements.txt"
    spec.write_text(FROZEN)
    monkeypatch.setenv("INPUT_VERIFICATION_REQUIREMENTS", str(spec))
    monkeypatch.delenv("INPUT_PREINSTALL", raising=False)

    # A real, isolated interpreter: provisioning must work against a
    # target environment, not contaminate the harness's own.
    venv = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)],
                   check=True, timeout=180)
    exe = str(venv / "bin" / "python")

    summary = run._provision_verification_deps(tmp_path, exe=exe)
    assert summary["ok"] is True, summary["reason"]
    assert summary["invalid"] == [] and summary["install_failures"] == []
    assert summary["version_mismatches"] == []
    assert summary["readiness_failures"] == []

    # The FINAL environment carries exactly the pinned versions.
    for dist, want in PINNED_VERSIONS.items():
        assert summary["verified_versions"].get(dist) == want, \
            (dist, summary["verified_versions"].get(dist), want)

    # Oracle readiness: the pinned reference's public API imports and
    # fits a synthetic probe (exercises the fastdtw C extension).
    probe = (
        "import numpy as np; "
        "from rsif.forest import RandomSimilarityIsolationForest; "
        "from rsif.rsif_data import RsifData; "
        "X = np.random.default_rng(7).normal(size=(40, 4)); "
        "m = RandomSimilarityIsolationForest(random_state=7); "
        "m.fit(X); s = m.predict(X); "
        "assert s.shape == (40,), s.shape; print('oracle-ready')"
    )
    check = subprocess.run([exe, "-c", probe], capture_output=True, text=True,
                           timeout=run._VERIFICATION_PROBE_TIMEOUT_S)
    assert check.returncode == 0, check.stderr[-800:]
    assert "oracle-ready" in check.stdout

    # Record the resolved environment for the evidence trail.
    freeze = subprocess.run([exe, "-m", "pip", "freeze"], capture_output=True,
                            text=True, timeout=120).stdout
    print("\n--- resolved environment (pip freeze) ---")
    print(freeze)
    print("--- summary ---")
    for key in ("required", "optional", "installed", "verified_versions"):
        print(f"{key}: {summary[key]}")
