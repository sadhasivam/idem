# IDEM Lab (`idem.web`)

IDEM Lab is a local engineering workbench for the IDEM SDK. It is an **optional consumer** of the
public SDK API. The core SDK never imports it, and every number it shows comes from an SDK call.

## Install and launch
```bash
uv pip install "idem-er[web]"                 # or: pip install 'idem-er[web]'
python -m idem.web --host 127.0.0.1 --port 8080 [--open]
```
* Loopback-only is enforced. A non-loopback `--host` (including `0.0.0.0` or any hostname other
  than `localhost`) is refused with exit status 2 unless you also pass
  `--allow-unauthenticated-remote`. The app has no authentication, so only opt in on a trusted
  network. `run_app()` applies the same rule (`allow_remote=True`).
* No CDN, remote fonts, telemetry or analytics. NiceGUI, Quasar, Vue, Plotly.js and ECharts are
  served from the installed packages. The browser smoke test fails if any request leaves
  127.0.0.1.
* Without the extra, `python -m idem.web` exits with a message saying to install `idem-er[web]`.

## Sharing on a server
To let people try it, deploy it behind a reverse proxy instead of opening the app itself:
`make deploy HOST=root@<server> [DOMAIN=lab.example.com]` (see `deploy/README.md`). The app
stays on `127.0.0.1:8080` as a systemd service. Caddy adds a login prompt, plus HTTPS when a
domain is set, and is the only public entry point.

## Architecture
```
idem/web/
  __main__.py            CLI (argparse; loopback enforced, explicit remote opt-in)
  app.py                 root() per browser tab: shell + ui.sub_pages routes; run_app()
  session.py             per-tab in-memory Session (forms, history, synthetic key, cancel event)
  navigation.py          NavItem model = capability-to-screen matrix
  theme.py               design tokens (dark default, light toggle), system fonts
  adapters.py            preparation, identity, catalog, benchmark adapters (pure Python)
  adapters_algorithms.py registry / similarity / phonetics adapters (pure Python)
  adapters_linkage.py    blocking / matching / resolution adapters (pure Python)
  adapters_probabilistic.py  comparison, Fellegi–Sunter, EM, evaluation, pipeline, TF-IDF adapters (0.4)
  docs_catalog.py        developer docs index for /docs (bundled docs or repo docs/; path-safe)
  components/            shell, widgets (tables, panels, code/JSON, diff, bars), params editor
  pages/                 one module per screen (probabilistic: comparison, model, inspector,
                         evaluation, pipeline; shared state in probabilistic_common.py)
  fixtures/              synthetic examples + linkage datasets (tools/build_lab_fixtures.py)
  assets/                favicon
```
* The adapters import no UI code, so they are unit-tested directly
  (`tests/web/test_adapters.py`), including checks that displayed values equal direct SDK calls.
* **State:** the app is a single page per tab. `root()` runs once per browser tab and creates a
  `Session`, which is passed to each page through `ui.sub_pages(data=...)`. Nothing is stored on
  disk, in browser storage or in URLs. When the tab's client is deleted, the session is cleared
  (forms, history, synthetic key) and any running job is cancelled. No temporary files are
  created; uploads are disabled.
* **Background work:** benchmarks run in a worker thread (`run.io_bound`) with progress polling
  and cancellation. One job per process (semaphore). Bounded records, repetitions and a 120 s
  limit.
* **Escaping:** untrusted text goes through `ui.label` (text content). Diff HTML is built with
  `html.escape` and NiceGUI's DOMPurify sanitizer. CSV exports neutralize formula prefixes
  (`= + - @ TAB CR`).
* **Secrets:** the Opaque ID page uses a random 32-byte key generated per tab. It is never
  displayed, exported, logged or put in a snippet. Snippets use placeholders for identifiers and
  keys, and include other input values only when you switch "include values" on.

## Capability-to-screen matrix
| Screen | SDK capability | Release | Status |
|---|---|---|---|
| Overview | version, capability counts, providers, session runs | 0.1 | Implemented |
| Text | `idem.text` (ordered steps, code points, diff, lossy warnings) | 0.1 / 0.2 | Implemented |
| Address | `AddressProcessor` sanitize/normalize/validate, canonical payload | 0.1 | Implemented |
| Organization | `normalize_organization_name` (+ opt-in legal suffix) | 0.1 | Implemented (no matching representation yet) |
| Canonicalization | `idem.identity.*_payload` (schema 1), byte comparison | 0.1 | Implemented |
| Opaque ID | `Tokenizer` with session-only synthetic key | 0.1 | Implemented |
| Similarity | `idem.algorithms` registry, similarity and distance functions | 0.2 | Implemented |
| Phonetics | Soundex, Metaphone, NYSIIS, Double Metaphone (English; primary and alternate codes) | 0.2 / 0.4 | Implemented (other encoders planned) |
| Catalog | registry metadata plus planned roadmap | 0.2 | Implemented |
| Blocking | `CandidateGenerator` and all 0.3 rules; recall, pair quality and missed matches with per-rule reasons (`evaluate_blocking`) | 0.3 | Implemented (uploads disabled) |
| Matching | weighted `Matcher`, decision bands, evaluation, configuration review (`review_matcher`), known-pair mode | 0.3 | Implemented |
| Comparison | `ComparisonSpec` levels, `Comparator`, vectors, declarative description and Python snippet | 0.4 | Implemented (manual levels; no custom code) |
| Model & EM | manual Fellegi–Sunter tables, labelled estimation, penalized EM with multi-start and cancellation, safe JSON export/import | 0.4 | Implemented (bounded: ≤ 300 iterations, ≤ 5 starts) |
| Inspector | one pair: levels, bits, waterfall, posterior, weighted similarity side by side | 0.4 | Implemented (synthetic labels) |
| Evaluation | entity-disjoint held-out split, confusion metrics, live thresholds, PR/ROC, reliability, three recall figures | 0.4 | Implemented (synthetic labels; not production accuracy) |
| End-to-end demo | prepare → block → compare → fit → score → decide → resolve; REVIEW pairs listed | 0.4 | Implemented |
| Resolution | `Resolver`: connected components, constrained single, complete and average linkage, Hungarian; score source: weighted or probability (demo result, ACCEPT only unless REVIEW is included) | 0.5 subset / 0.4 | Implemented (dendrogram, DBSCAN planned) |
| Benchmarks | thin runner over public SDK calls | 0.1+ | Implemented |
| Docs | repository `docs/` (architecture, ADRs, specifications, roadmap) rendered as Markdown with Mermaid | — | Implemented |

## Developer docs (`/docs`)
The Docs page (sidebar "Docs" link, or the book icon in the header) renders every Markdown file
in `docs/`, grouped into Overview, Decisions, Specifications, Planning and Operations, with a
filter. `docs/` is bundled into the wheel as `idem/web/_docs` (hatch `force-include`), so the page
also works for `pip install 'idem-er[web]'`. In a source checkout it reads `docs/` directly.
Links between docs are rewritten to `/docs?doc=...`. Only indexed `.md` files can be opened.
Mermaid diagrams render with NiceGUI's bundled Mermaid. There is no API reference page: each
workbench's Python tab and the Catalog screen cover that. Screenshots live in
`media/screenshots/` and are not part of the docs.

## Limits
| Limit | Value |
|---|---|
| Text input | 2,000 characters; similarity inputs 500 |
| Canonicalization JSON | 10,000 characters |
| Candidate table | 500 rows shown (statistics cover all candidates) |
| Graph | 300 nodes rendered; a truncation notice is shown; the table lists every cluster |
| Benchmarks | ≤ 20,000 records, ≤ 5 repetitions, 120 s, one job at a time |
| Probabilistic (0.4) | EM ≤ 300 iterations and ≤ 5 starts; ≤ 20,000 candidates or vectors per fit; JSON import ≤ 64 KB; corpus ≤ 5,000 lines; TF-IDF/soft TF-IDF on the Similarity page |

## Adding an algorithm or workbench
1. Implement the algorithm in the SDK (never in `idem.web`), with tests and known answers.
2. Register it in `idem/algorithms/catalog.py` with full metadata and typed `Parameter`s. The
   Similarity, Phonetics and Catalog screens and the parameter controls pick it up automatically.
3. Regenerate `docs/algorithms.md` (`python tools/gen_algorithm_docs.py > docs/algorithms.md`)
   and update `docs/roadmap-matrix.md`.
4. For a new screen: add a `NavItem` in `navigation.py`, a pure adapter function (with a test
   comparing it to direct SDK calls), a page module in `pages/`, and a route in `app.py`.

## Tests
```bash
.venv/bin/python -m pytest -q tests/web                                      # adapters, CLI, simulated UI, browser
IDEM_SCREENSHOT_DIR=media/screenshots .venv/bin/python -m pytest -q tests/web/test_browser.py   # refresh screenshots
```
The browser tests use Playwright with the locally installed Chrome (`browser-test` extra) and
are skipped when either is unavailable. Screenshots of every screen are in `media/screenshots/`.

## Known limitations
* Uploads are disabled. Linkage screens use the bundled synthetic datasets (40 + 55 records,
  33 labelled pairs).
* Matching weights and thresholds are illustrative, not trained or calibrated. Precision and
  recall are computed on the synthetic labels only.
* Probabilistic screens: models live only in the tab's session; export a model to keep it. EM and
  labelled fits use the synthetic labels or none (EM), and their output is only as good as the
  declared prior scope. Warnings are shown next to every fit.
* No authentication. Do not expose the app beyond loopback.
* Charts use one neutral palette in both themes. Every chart has a table view or accompanying
  table.
