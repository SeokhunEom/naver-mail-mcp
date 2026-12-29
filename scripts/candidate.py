"""Verify the distributions from one CI build before testing or handing them off."""

import argparse
import hashlib
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("commit")
    parser.add_argument("run")
    args = parser.parse_args()

    if (args.source / "COMMIT").read_text().strip() != args.commit:
        raise SystemExit("Unexpected source commit")
    if (args.source / "RUN").read_text().strip() != args.run:
        raise SystemExit("Unexpected workflow attempt")

    checksums = []
    for pattern in ("*.whl", "*.tar.gz"):
        packages = list(args.source.glob(pattern))
        if len(packages) != 1:
            raise SystemExit(f"Expected exactly one {pattern} package")
        package = packages[0]
        checksums.append(f"{hashlib.sha256(package.read_bytes()).hexdigest()}  {package.name}")
    if checksums != (args.source / "SHA256SUMS").read_text().splitlines():
        raise SystemExit("Package checksum mismatch")


if __name__ == "__main__":
    main()
