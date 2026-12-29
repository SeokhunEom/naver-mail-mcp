"""Transfer CI distributions without uploading plaintext to public Actions."""

import argparse
import hashlib
import io
import os
from pathlib import Path
from zipfile import ZipFile

from cryptography.fernet import Fernet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    pack = commands.add_parser("pack")
    unpack = commands.add_parser("unpack")
    for command in (pack, unpack):
        command.add_argument("source", type=Path)
        command.add_argument("destination", type=Path)
    unpack.add_argument("commit")
    unpack.add_argument("run")
    args = parser.parse_args()
    cipher = Fernet(os.environ["CANDIDATE_KEY"])
    if args.operation == "pack":
        buffer = io.BytesIO()
        with ZipFile(buffer, "w") as archive:
            for path in sorted(args.source.iterdir()):
                if path.is_file() and not path.name.startswith("."):
                    archive.write(path, path.name)
        with args.destination.open("xb") as output:
            output.write(cipher.encrypt(buffer.getvalue()))
    else:
        payload = cipher.decrypt(args.source.read_bytes())
        with ZipFile(io.BytesIO(payload)) as archive:
            if archive.read("COMMIT").decode().strip() != args.commit:
                raise SystemExit("Unexpected source commit")
            if archive.read("RUN").decode().strip() != args.run:
                raise SystemExit("Unexpected workflow attempt")
            checksums = []
            for suffix in (".whl", ".tar.gz"):
                (name,) = [n for n in archive.namelist() if n.endswith(suffix)]
                checksums.append(f"{hashlib.sha256(archive.read(name)).hexdigest()}  {name}")
            if checksums != archive.read("SHA256SUMS").decode().splitlines():
                raise SystemExit("Package checksum mismatch")
            args.destination.mkdir(mode=0o700, parents=True)
            archive.extractall(args.destination)


if __name__ == "__main__":
    main()
