# Author: @SaadZarook
"""Compare two builds of the release wheel, for same_wheel.sh: the same file, or which files differ.

python same_wheel.py <wheel> <wheel>
"""

import hashlib
import sys
import zipfile
from pathlib import Path


def sha256(path: Path) -> str:
    """The file's sha256, as the release notes give it."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def differing(first: Path, second: Path) -> list[str]:
    """The names in either wheel whose bytes, or presence, differ."""
    with zipfile.ZipFile(first) as a, zipfile.ZipFile(second) as b:
        names = sorted(set(a.namelist()) | set(b.namelist()))
        in_a, in_b = set(a.namelist()), set(b.namelist())
        return [
            name
            for name in names
            if name not in in_a or name not in in_b or a.read(name) != b.read(name)
        ]


def main(first: Path, second: Path) -> int:
    """Print both sha256s; return 1, naming what differs, unless the wheels are one file."""
    one, two = sha256(first), sha256(second)
    print(f"sha256 {one}  {first.name}")
    print(f"sha256 {two}  {second.name}")
    if one == two:
        print("the same file")
        return 0
    names = differing(first, second)
    for name in names:
        print(f"differs: {name}")
    if not names:
        print("differs: no file inside, so the archive itself (order, dates or compression)")
    return 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
