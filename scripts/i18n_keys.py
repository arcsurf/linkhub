"""Lista los textos traducibles del panel: _("…") / _h("…") en los templates y N_("…") en Python.

Uso:  python scripts/i18n_keys.py            → imprime las claves (JSON)
      python scripts/i18n_keys.py --check    → muestra qué claves faltan o sobran en cada app/web/locales/*.json
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_CALL = re.compile(r"""\b_h?\(\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""")
# Textos que llegan a los templates como datos (categorías, estado de la tarjeta, tipos de cliente MCP).
# Los nombres propios y de archivo que también pasan por _() se muestran igual en todos los idiomas.
EXTRA = ["Social media", "Productivity", "Development", "Other", "Public data", "Configured",
         "Agent", "Desktop", "Tool"]


def keys() -> list[str]:
    found: set[str] = set()
    for path in (ROOT / "app" / "web" / "templates").glob("*.html"):
        for m in TEMPLATE_CALL.finditer(path.read_text(encoding="utf-8")):
            raw = m.group(1) if m.group(1) is not None else m.group(2)
            found.add(raw.encode().decode("unicode_escape").encode("latin-1").decode("utf-8"))
    for path in (ROOT / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "N_"
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found.add(node.args[0].value)
    found.update(EXTRA)
    return sorted(found)


PLACEHOLDER = re.compile(r"\{[a-z_]+\}")
TAG = re.compile(r"</?[a-z]+")


def shape_problems(key: str, value: str) -> list[str]:
    """La traducción tiene que conservar los mismos {parámetros} y las mismas etiquetas HTML."""
    out = []
    if sorted(PLACEHOLDER.findall(key)) != sorted(PLACEHOLDER.findall(value)):
        out.append("parámetros distintos")
    if sorted(TAG.findall(key)) != sorted(TAG.findall(value)):
        out.append("etiquetas HTML distintas")
    if not value.strip():
        out.append("vacía")
    return out


def main() -> int:
    ks = keys()
    if "--check" not in sys.argv:
        print(json.dumps(ks, ensure_ascii=False, indent=1))
        return 0
    bad = 0
    for path in sorted((ROOT / "app" / "web" / "locales").glob("*.json")):
        cat = json.loads(path.read_text(encoding="utf-8"))
        missing, extra = [k for k in ks if k not in cat], [k for k in cat if k not in ks]
        print(f"{path.name}: {len(cat)} claves, faltan {len(missing)}, sobran {len(extra)}")
        for k in missing:
            print("  - falta:", k)
        for k in extra:
            print("  - sobra:", k)
        shape = [(k, p) for k, v in cat.items() for p in shape_problems(k, v)]
        for k, p in shape:
            print(f"  - {p}: {k}")
        bad += len(missing) + len(extra) + len(shape)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
