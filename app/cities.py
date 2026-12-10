"""Maintained city list (app/data/cities.json) plus any city used by a route."""
import json
from pathlib import Path

CITIES = json.loads((Path(__file__).parent / "data" / "cities.json").read_text(encoding="utf-8"))
ALIASES = {a.lower(): c["name"] for c in CITIES for a in c["aliases"] + [c["name"]]}


def canonical(name):
    name = str(name or "").strip()
    return ALIASES.get(name.lower(), name.title())


def suggest(query, extra=(), limit=8):
    q = str(query or "").strip().lower()
    if not q:
        return []
    known = {c["name"]: [c["name"], *c["aliases"]] for c in CITIES}
    for name in extra:
        known.setdefault(name, [name])
    ranked = []  # ties keep the list order, which puts the bigger cities first
    for order, (name, forms) in enumerate(known.items()):
        forms = [f.lower() for f in forms]
        if forms[0].startswith(q):
            ranked.append((0, order, name))
        elif any(f.startswith(q) for f in forms):
            ranked.append((1, order, name))
        elif len(q) > 2 and any(q in f for f in forms):
            ranked.append((2, order, name))
    return [n for _, _, n in sorted(ranked)][:limit]
