# Author: @SaadZarook
"""What owl demo carries: invented data in one file, and the two fake APIs (docs/owl-demo.md)."""

from pathlib import Path

FAKES = ("payments.py", "door_controller.py")


def fakes_folder() -> Path:
    """The fake APIs: in the wheel as package data, or in a checkout under dev/fakes."""
    bundled = Path(__file__).resolve().parent / "fakes"
    if bundled.is_dir():
        return bundled
    return Path(__file__).resolve().parents[3] / "dev" / "fakes"
