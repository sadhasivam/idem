# ADR-0008: IDEM Lab as an optional NiceGUI consumer

* Status: Accepted (2026-12-10)

## Decision
* `idem.web` ships inside the same wheel. Its dependencies (NiceGUI ≥ 4.1 < 5, Plotly ≥ 6) are
  installed only through the `web` extra. The core never imports `idem.web`; a test enforces this.
* The app is a single page per browser tab (`ui.run(root)` with `ui.sub_pages`). Session state is
  in memory only and cleared when the tab's client is deleted. No storage, database or temporary
  files.
* Charts use NiceGUI's bundled Plotly; the graph uses NiceGUI's bundled ECharts instead of
  Cytoscape.js, which would have needed a separately bundled asset. Both are served locally.
* Presentation adapters are pure Python and tested against direct SDK calls. Pages contain no
  algorithmic logic. The only exception is visual diff highlighting (difflib opcodes), which
  never produces scores.
* Loopback-only is enforced. A non-loopback host is refused (CLI exit 2, `run_app` raises
  `RemoteBindRefused`) unless the caller opts in with `--allow-unauthenticated-remote` /
  `allow_remote=True`. No authentication is provided. (Amended 2026-12-10: previously a warning
  only.)

## Consequences
* Installing the base wheel stays dependency-free. The web extra pulls a large transitive set
  (FastAPI, uvicorn and others) that must be approved for the internal Artifactory.
* NiceGUI 4.x specifics (sub_pages, user simulation) are relied on; the extra pins `<5`.
