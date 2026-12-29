"""Transfer CI distributions without uploading plaintext to public Actions."""

import argparse
import io
import os
from pathlib import Path
from zipfile import ZipFile

from cryptography.fernet import Fernet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["pack", "unpack"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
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
            args.destination.mkdir(mode=0o700, parents=True)
            archive.extractall(args.destination)


if __name__ == "__main__":
    main()
