"""Exercise the CI candidate verifier through its command-line interface."""

import hashlib
import subprocess
import sys
from pathlib import Path


def test_candidate_requires_matching_commit_attempt_and_packages(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts/candidate.py"
    source = tmp_path / "input"
    source.mkdir()
    (source / "COMMIT").write_bytes(b"abc")
    (source / "RUN").write_text("42-1")
    names = ["test.whl", "test.tar.gz"]
    checksums = []
    for name in names:
        (source / name).write_bytes(b"package")
        checksums.append(f"{hashlib.sha256(b'package').hexdigest()}  {name}")
    (source / "SHA256SUMS").write_text("\n".join(checksums))

    def verify(commit="abc", run="42-1"):
        return subprocess.run(
            [sys.executable, script, source, commit, run], capture_output=True
        ).returncode

    assert verify() == 0
    assert verify(run="42-2") != 0
    assert verify(commit="def") != 0
    extra = source / "extra.whl"
    extra.write_bytes(b"package")
    assert verify() != 0
    extra.unlink()
    (source / names[0]).write_bytes(b"changed")
    assert verify() != 0
    (source / names[0]).unlink()
    assert verify() != 0
