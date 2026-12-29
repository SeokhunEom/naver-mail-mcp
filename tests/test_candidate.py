"""Exercise the CI archive through its command-line interface."""

import os
import subprocess
import sys
from pathlib import Path


def test_only_the_matching_key_restores_the_candidate(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts/candidate.py"
    source = tmp_path / "input"
    source.mkdir()
    (source / "COMMIT").write_bytes(b"abc")
    bundle = tmp_path / "candidate.enc"
    output = tmp_path / "output"

    def transfer(*args, key=b"a"):
        import base64

        return subprocess.run(
            [sys.executable, script, *args],
            env={**os.environ, "CANDIDATE_KEY": base64.urlsafe_b64encode(key * 32).decode()},
            capture_output=True,
        )

    assert transfer("pack", source, bundle).returncode == 0
    assert transfer("unpack", bundle, output, key=b"b").returncode != 0
    assert not output.exists()
    assert transfer("unpack", bundle, output).returncode == 0
    assert (output / "COMMIT").read_bytes() == b"abc"
    assert transfer("unpack", bundle, output).returncode != 0
