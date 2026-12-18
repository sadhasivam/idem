"""Generate docs/algorithms.md from the algorithm registry (development tool).

    python tools/gen_algorithm_docs.py > docs/algorithms.md
"""

from __future__ import annotations

from idem import __version__, algorithms


def main() -> None:
    print("# Algorithm specifications (registry)\n")
    print(f"Generated from `idem.algorithms` (idem {__version__}). Every entry is implemented and tested. "
          "Entries marked *fitted* are metadata for corpus models you fit yourself (for example "
          "`idem.similarity.TfidfModel`) and cannot be created from the registry. Planned algorithms are "
          "listed in `docs/roadmap-matrix.md` and are not registered.\n")
    print("Conventions: Unicode code points (not graphemes); `None` inputs are rejected (callers choose a missing-value "
          "policy); similarities are in [0, 1] and are never match probabilities.\n")
    for category in ("similarity", "distance", "phonetic", "text"):
        specs = algorithms.list(category=category)
        print(f"## {category.title()} ({len(specs)})\n")
        for s in specs:
            print(f"### {s.name} — `{s.id}` v{s.version}\n")
            rng = "—" if s.score_range is None else f"[{s.score_range[0]}, {s.score_range[1]}]"
            print(f"- **Input → output:** {s.input_type} → {s.output_type} ({s.units}); range {rng}; {s.direction}")
            print(f"- **Symmetric:** {s.symmetric} · **Deterministic:** {s.deterministic} · **Languages:** "
                  f"{', '.join(s.languages)} · **Unicode:** {s.unicode}")
            print(f"- **Empty input:** {s.empty} · **Missing:** {s.missing}")
            print(f"- **Complexity:** {s.complexity or '—'} · **Backend:** {s.backend} · **Dependencies:** "
                  f"{', '.join(s.dependencies) or 'none'} · **Suitable for identity/security:** {s.security_suitable}")
            if s.parameters:
                params = "; ".join(f"`{p.name}` ({p.type}, default {p.default!r}"
                                   + (f", range {p.minimum}..{p.maximum}" if p.minimum is not None or p.maximum is not None else "")
                                   + f") — {p.description}" for p in s.parameters)
                print(f"- **Parameters:** {params}")
            if s.references:
                print(f"- **References:** {'; '.join(s.references)}")
            if s.fitted:
                print("- **Fitted model:** yes (metadata only; not executable from the registry)")
            if s.notes:
                print(f"- **Notes:** {s.notes}")
            print()


if __name__ == "__main__":
    main()
