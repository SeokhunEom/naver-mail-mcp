"""Exercise the CI archive through its command-line interface."""

import base64
import hashlib
import os
import subprocess
import sys
from pathlib import Path


def test_only_the_matching_key_restores_the_candidate(tmp_path):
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
    bundle = tmp_path / "candidate.enc"
    output = tmp_path / "output"

    def transfer(*args, key=b"a"):
        return subprocess.run(
            [sys.executable, script, *args],
            env={**os.environ, "CANDIDATE_KEY": base64.urlsafe_b64encode(key * 32).decode()},
            capture_output=True,
        )

    assert transfer("pack", source, bundle).returncode == 0
    assert transfer("unpack", bundle, output, "abc", "42-1", key=b"b").returncode != 0
    assert not output.exists()
    assert transfer("unpack", bundle, output, "abc", "42-2").returncode != 0
    assert transfer("unpack", bundle, output, "def", "42-1").returncode != 0
    assert transfer("unpack", bundle, output, "abc", "42-1").returncode == 0
    assert (output / "COMMIT").read_bytes() == b"abc"
    assert transfer("unpack", bundle, output, "abc", "42-1").returncode != 0

    (source / names[0]).write_bytes(b"changed")
    changed = tmp_path / "changed.enc"
    assert transfer("pack", source, changed).returncode == 0
    assert transfer("unpack", changed, tmp_path / "changed", "abc", "42-1").returncode != 0
