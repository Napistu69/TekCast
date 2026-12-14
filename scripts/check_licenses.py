"""Release gate for the licence texts that ship with TekCast.

    python scripts/check_licenses.py licenses                 # the repository folder
    python scripts/check_licenses.py dist/TekCast             # a built program folder
    python scripts/check_licenses.py release/TekCast-...zip   # the portable zip

Fails when:
  * a GPL licence text is present (by name: COPYING, COPYING.GPL*, COPYING3, gpl-*.txt ...; or by its heading
    "GNU GENERAL PUBLIC LICENSE", which also catches a GPL text under another name),
  * a file is not on the list of texts for components that really ship (EXPECTED),
  * an expected text is missing,
  * a text differs from the one in the repository's licenses/ folder.
The GCC Runtime Library Exception is allowed: it is an exception to the GPL, not the GPL itself."""
from __future__ import annotations

import fnmatch
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "licenses")

EXPECTED = {
    "README.txt", "MIT-TekCast.txt", "LGPL-2.1.txt", "LGPL-3.0.txt", "PSF-2.0-Python.txt",
    "BSD-2-Clause-feedparser.txt", "BSD-sgmllib3k.txt", "ISC-libass.txt", "BSD-2-Clause-dav1d.txt",
    "FTL-FreeType.txt", "MIT-HarfBuzz.txt", "MIT-brotli.txt", "MIT-expat.txt", "MIT-libffi.txt",
    "MIT-fontconfig.txt", "BSD-3-Clause-PCRE2.txt", "libpng.txt", "bzip2.txt", "zlib.txt",
    "zlib-libunibreak.txt", "Apache-2.0.txt", "Apache-2.0-shaderc.txt", "Apache-2.0-SPIRV-Cross.txt",
    "BSD-libwinpthread.txt", "GCC-Runtime-Library-Exception-3.1.txt", "SQLite-public-domain.txt",
}
GPL_NAMES = ["COPYING", "COPYING.txt", "COPYING3", "COPYING3.txt", "COPYING.GPL*", "COPYING.GPLv*",
             "gpl-*.txt", "gpl*.txt", "GPL*", "LICENSE.GPL*", "COPYING.LIB"]
GPL_HEADING = re.compile(r"^\s*GNU GENERAL PUBLIC LICENSE\s*$", re.M)


def is_gpl_name(name: str) -> bool:
    return any(fnmatch.fnmatch(name.lower(), p.lower()) for p in GPL_NAMES)


def read_folder(target: str) -> dict[str, bytes]:
    folder = target
    if os.path.isdir(os.path.join(target, "_internal", "licenses")):
        folder = os.path.join(target, "_internal", "licenses")
    elif os.path.isdir(os.path.join(target, "licenses")) and not os.path.basename(target) == "licenses":
        folder = os.path.join(target, "licenses")
    if not os.path.isdir(folder):
        raise SystemExit(f"FAIL: no licenses folder in {target}")
    out = {}
    for name in sorted(os.listdir(folder)):
        p = os.path.join(folder, name)
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                out[name] = fh.read()
        else:
            out[name + "/"] = b""
    return out


def read_zip(target: str) -> dict[str, bytes]:
    out = {}
    with zipfile.ZipFile(target) as z:
        for info in z.infolist():
            parts = info.filename.replace(chr(92), "/").split("/")
            if "licenses" in parts[:-1] and not info.is_dir():
                out[parts[-1]] = z.read(info)
            elif "licenses" in parts[:-1] and info.is_dir() and parts[-1] != "licenses":
                out[parts[-1] + "/"] = b""
    if not out:
        raise SystemExit(f"FAIL: no licenses folder inside {target}")
    return out


def check(files: dict[str, bytes]) -> list[str]:
    problems = []
    for name, data in files.items():
        text = data.decode("utf-8", "replace")
        if is_gpl_name(name.rstrip("/")):
            problems.append(f"GPL licence text by name: {name}")
        elif GPL_HEADING.search(text):
            problems.append(f"GPL licence text by content: {name}")
        if name not in EXPECTED:
            problems.append(f"unexpected file in licenses: {name}")
    for name in sorted(EXPECTED - set(files)):
        problems.append(f"missing licence text: {name}")
    for name in sorted(EXPECTED & set(files)):
        src = os.path.join(SOURCE, name)
        if os.path.isfile(src):
            with open(src, "rb") as fh:
                if fh.read() != files[name]:
                    problems.append(f"{name} differs from licenses/{name} in the repository")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    target = argv[1]
    files = read_zip(target) if target.lower().endswith(".zip") else read_folder(target)
    problems = check(files)
    print(f"{target}: {len(files)} licence files")
    for name in sorted(files):
        print("  " + name)
    for p in problems:
        print("FAIL: " + p)
    print("BLOCKED: fix the licenses folder" if problems else "CLEAN: licence texts match what ships")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
