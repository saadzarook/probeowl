# Author: @SaadZarook
"""Check what PyPI will show for a wheel: its description, links, classifiers, and no email.

    python dev/release/pypi_page.py dist/probeowl-<version>-py3-none-any.whl

PyPI builds a project's page from the wheel's metadata alone. A page with no description or
links tells a newcomer nothing (#340), and a link that works in the repository, such as
docs/design.md, is broken there. `twine check --strict` says whether the description renders;
this says whether it is the page we mean to publish.
"""

import re
import sys
import zipfile
from email import message_from_string

URL_LABELS = ("Homepage", "Documentation", "Source", "Changelog", "Issues", "Security policy")
CLASSIFIERS = (
    "Development Status :: 3 - Alpha",
    "Operating System :: MacOS",
    "Operating System :: Microsoft :: Windows",
    "Operating System :: POSIX :: Linux",
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
    "Programming Language :: Python :: 3.14",
    "Programming Language :: Python :: 3.15",
    "Topic :: Database",
    "Topic :: Software Development :: Quality Assurance",
    "Topic :: Software Development :: Testing",
)
SITE = "https://saadzarook.github.io/probeowl/"
REPOSITORY = "https://github.com/saadzarook/probeowl"
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# A Markdown link or image's target, and an HTML src or href.
_TARGET = re.compile(r"""\]\(\s*<?([^)\s>]+)|(?:src|href)\s*=\s*["']([^"']+)""")
_AUTOLINK = re.compile(r"<(https?://[^>\s]+)>")
_IMAGE = re.compile(r"""!\[[^\]]*\]\(\s*<?([^)\s>]+)|<img[^>]*\bsrc\s*=\s*["']([^"']+)""")
_AT_A_REF = re.compile(re.escape(REPOSITORY) + r"/(?:blob|tree|raw)/([^/]+)/")
_VERSION_CLASSIFIER = re.compile(r"Programming Language :: Python :: 3\.(\d+)$")
_LOWEST_PYTHON = re.compile(r">=\s*3\.(\d+)")


def problems(metadata: str) -> list[str]:
    """What is wrong with a wheel's METADATA as PyPI's page; empty when nothing is."""
    message = message_from_string(metadata)
    version = message["Version"]
    description = message.get_payload()
    found: list[str] = []

    if message["Description-Content-Type"] != "text/markdown":
        found.append("the description is not declared as Markdown (Description-Content-Type)")
    if not isinstance(description, str) or len(description.strip()) < 1000:
        found.append("there is no description, or it is under 1,000 characters")
        description = ""

    urls = dict(value.split(", ", 1) for value in message.get_all("Project-URL") or [])
    for label in URL_LABELS:
        if not urls.get(label, "").startswith("https://"):
            found.append(f"no https Project-URL for {label}")

    for classifier in CLASSIFIERS:
        if classifier not in (message.get_all("Classifier") or []):
            found.append(f"no classifier: {classifier}")
    # The lowest Python the page lists is the lowest one that can install it.
    listed = [
        int(match[1])
        for classifier in message.get_all("Classifier") or []
        if (match := _VERSION_CLASSIFIER.match(classifier))
    ]
    lowest = _LOWEST_PYTHON.search(message["Requires-Python"] or "")
    if lowest is None:
        found.append("Requires-Python names no lowest Python version")
    elif listed and min(listed) != int(lowest[1]):
        found.append(
            f"the lowest Python classifier is 3.{min(listed)}, "
            f"but Requires-Python starts at 3.{lowest[1]}"
        )
    if message["License-Expression"] != "Apache-2.0":
        found.append("the licence is not the expression Apache-2.0")
    if not message["Keywords"]:
        found.append("no keywords")

    for field in ("Author-email", "Maintainer-email"):
        if message[field]:
            found.append(f"{field} is set: no email address goes in the metadata")
    header = metadata.split("\n\n", 1)[0]
    if _EMAIL.search(header) or _EMAIL.search(description):
        found.append("an email address is in the metadata or the description")

    targets = [a or b for a, b in _TARGET.findall(description)] + _AUTOLINK.findall(description)
    for target in targets:
        if not target.startswith("https://"):
            found.append(f"a link or image that is not an absolute https address: {target}")
    for image in (a or b for a, b in _IMAGE.findall(description)):
        if not image.startswith(SITE):
            found.append(f"an image that is not from the site: {image}")
    for ref in _AT_A_REF.findall(description):
        if ref != f"v{version}":
            found.append(f"a GitHub link at {ref}, not at this release's tag v{version}")
    return found


def metadata_of(wheel: str) -> str:
    """The METADATA file of a wheel, as text."""
    with zipfile.ZipFile(wheel) as archive:
        [name] = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        return archive.read(name).decode("utf-8")


def main() -> int:
    """Print each problem with the wheel's page and return 1, or say it is as meant."""
    found = problems(metadata_of(sys.argv[1]))
    for problem in found:
        print(f"PyPI page: {problem}", file=sys.stderr)
    if not found:
        print("PyPI page: a Markdown description, six links, classifiers, no email address")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
