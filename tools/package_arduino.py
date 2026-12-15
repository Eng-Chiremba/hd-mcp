"""Build an Arduino IDE 'Add .ZIP Library' artifact from checked-in sources."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "arduino" / "HDMCP"
OUTPUT = ROOT / "dist" / "HDMCP-0.1.0.zip"


def main():
    OUTPUT.parent.mkdir(exist_ok=True)
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(LIBRARY.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(LIBRARY.parent).as_posix())
    print(OUTPUT)


if __name__ == "__main__":
    main()
