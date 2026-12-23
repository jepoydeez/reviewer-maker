"""Collects the licences of every package the app is built with into THIRD_PARTY_LICENSES.txt."""
import re
from importlib import metadata
from pathlib import Path
SKIP = {"pip", "pyinstaller", "pyinstaller-hooks-contrib", "setuptools", "wheel", "altgraph", "pefile", "macholib"}
out = []
for d in sorted(metadata.distributions(), key=lambda d: (d.metadata["Name"] or "").lower()):
    name = d.metadata["Name"]
    if not name or name.lower() in SKIP:
        continue
    kind = d.metadata.get("License-Expression") or next((c.split("::")[-1].strip() for c in d.metadata.get_all("Classifier") or [] if c.startswith("License ::")), "") or (d.metadata.get("License") or "see the project's page").split("\n")[0][:100]
    texts = []
    for f in d.files or []:
        if re.search(r"(licen[cs]e|copying|notice|authors)[^/]*$", str(f), re.I) and not str(f).endswith((".py", ".pyc")):
            try:
                texts.append(Path(d.locate_file(f)).read_text(encoding="utf-8", errors="replace").strip())
            except OSError:
                pass
    page = d.metadata.get("Home-page") or next((u.split(",", 1)[1].strip() for u in d.metadata.get_all("Project-URL") or []), "")
    out.append(f"{'=' * 90}\n{name} {d.version}\nLicence: {kind}\n{page}\n\n" + "\n\n".join(dict.fromkeys(texts)))
root = Path(__file__).parent.parent
katex = (root / "rm" / "static" / "katex" / "LICENSE").read_text(encoding="utf-8")
(root / "THIRD_PARTY_LICENSES.txt").write_text("Reviewer Maker includes these packages, and Python itself (PSF licence, https://docs.python.org/3/license.html).\n\n" + "\n\n".join(out) +
                                               f"\n\n{'=' * 90}\nKaTeX\n\n{katex}\n", encoding="utf-8")
print(len(out), "packages")
