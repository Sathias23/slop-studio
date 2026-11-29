# Findings Ledger — slop-studio — 2026-11-18

Working document. The deliverable is `2026-11-18-review.md`.

## Inventory notes

- 141 tracked files at `a6b7814` (main, clean tree, v0.5.9 + unreleased FLUX 3 templates).
- Python source: 19 modules in `slop_studio/`, about 6,500 lines (2,757 statements). Largest: `backends/local.py` 937, `server.py` 842, `backends/router.py` 685, `backends/cloud.py` 500, `models.py` 485.
- Tests: 16 files, about 13,300 lines, 914 collected tests.
- Assets: 36 starter templates (72 JSON files + README), 2 slash commands, 1 CLAUDE.md template.
- Entry points: `slop-studio` console script → `slop_studio/cli.py:main`; `main.py` legacy shim; `slop_studio/server.py` `__main__` (used by the `.mcpb` manifest).
- Tooling: uv + `uv.lock`, ruff (lint + format), pre-commit, pytest + respx, three GitHub workflows (CI, Claude, MCPB release), Greptile config.
- Oddities: `slop_studio/comfyui.py` is a compatibility shim kept for tests; `slop_studio/sloppify.py` is unregistered; `docs/prompt_synonymiser.py` is a reference script; code comments point at gitignored `_bmad-output/` documents.

## Architecture notes

```
Claude Code / Claude Desktop (MCP client, stdio)
        │
slop_studio/server.py ── FastMCP, 14 tools, safe_tool wrapper
        │                 ComfyUIManager (lazy spawn, idle shutdown, PID file)
        ├── templates.py ── CRUD + metadata validation over <templates>/*.json + *.meta.json
        ├── models.py ───── check_requirements / download_models → ComfyUI models dir
        ├── bluesky.py ──── atproto client, images confined to OUTPUT_DIR
        ├── gallery.py ──── static HTML gallery
        └── backends/router.py ── picks backend per template, prefixes prompt ids
                ├── backends/local.py ── module-level orchestrators → local ComfyUI HTTP
                └── backends/cloud.py ── CloudBackend → Comfy Cloud REST
config.py (env → config.toml → defaults, resolved at import) · errors.py (terminal/transient dicts)
process.py (spawn/kill/alive/cmdline per OS) · cli.py + init.py + mcpb.py (auth, scaffold, packaging)
```

Trust boundaries: (1) tool arguments come from an LLM that may be prompt-injected — template names, file paths, prompt ids, template metadata; (2) HTTP responses from ComfyUI, Comfy Cloud, Hugging Face; (3) the filesystem — templates dir, output dir, ComfyUI models dir, `~/.config/slop-studio/`; (4) secrets — Comfy Cloud key, Bluesky app password, HF/Civitai tokens.

## Verification runs (read-only)

- `ruff check .` clean; `ruff format --check .` clean (42 files).
- `pytest` on Windows 11 / Python 3.11.16: 862 passed, 17 failed, 35 skipped in 16 s. All 17 failures are POSIX assumptions in tests (file modes, `/` paths, `os.getpgid`).
- Coverage (ephemeral `pytest-cov`): 87 % overall. cloud 97, bluesky 94, templates 91, models 91, init 91, cli 90, config 87, local 86, server 84, mcpb 82, router 78, process 74, sloppify 60.
- `_validate_template_name(r"C:\Users\x\evil")` → accepted; `Path(templates) / name` resolves outside the templates dir.
- `shlex.split(r"C:\ComfyUI\venv\Scripts\python.exe C:\ComfyUI\main.py")` → `['C:ComfyUIvenvScriptspython.exe', 'C:ComfyUImain.py']`.
- `where wmic` → not found on this machine (Windows 11 build 26200).
- `check_next_job(["abc"], 0)` against a permanently failed job → `failed: []`, `remaining: ["abc"]` on every call.
- Starter templates: 64 `model_requirements` entries, all huggingface.co `.safetensors`, 54 without `sha256`.

## Findings

### F-001 | Medium | Architecture | slop_studio/backends/router.py:244
Two parallel orchestration paths (local module functions vs router cloud functions); `LocalBackend` methods unused in production. Effort: L
### F-002 | Medium | Architecture | slop_studio/comfyui.py:106
Forwarding shim + per-test module reload, forced by import-time config constants. Effort: M
### F-003 | Low | Architecture | slop_studio/server.py:66
`ComfyUIManager` lives in server.py; config paths and credential lookup duplicated across modules. Effort: M
### F-004 | High | Code quality | slop_studio/backends/local.py:717
Failed jobs are never reported with `wait=0`; need three poll cycles otherwise. Same in router.py:472. Effort: S
### F-005 | Medium | Code quality | slop_studio/server.py:378
Single global PID file; a second server instance kills a live session's ComfyUI (POSIX). Effort: M
### F-006 | Medium | Code quality | slop_studio/templates.py:377
`update_template` writes the workflow before validating metadata. Effort: S
### F-007 | Medium | Code quality | slop_studio/backends/local.py:88
`get_image` returns only the first output file. Effort: M
### F-008 | Low | Code quality | slop_studio/templates.py:267
One malformed meta file breaks `list_templates`. Effort: S
### F-009 | Low | Code quality | slop_studio/init.py:235
`init` reports file count as template count and overwrites edited templates. Effort: S
### F-010 | Low | Code quality | slop_studio/backends/local.py:606
Unknown prompt ids are "pending" forever. Effort: M
### F-011 | Low | Coding standards | slop_studio/server.py:178
Blocking subprocess and file calls on async paths, against the project's own rule. Effort: S
### F-012 | High | Security | slop_studio/templates.py:11
Template-name validation misses `\`, `:` and absolute paths; arbitrary `.json` write/read/delete on Windows. Effort: S
### F-013 | Medium | Security | slop_studio/backends/local.py:462
`queue_prompt` path never validates `template_name`. Effort: S
### F-014 | Medium | Security | slop_studio/templates.py:207
Model downloads accept any https host and any file extension; 54 of 64 shipped entries have no sha256. Effort: M
### F-015 | Low | Security | slop_studio/gallery.py:154
JSON embedded in `<script>` without escaping `</`. Effort: S
### F-016 | Info | Security | slop_studio/backends/cloud.py:446
Image inputs may be any image on disk and are uploaded to the cloud backend.
### F-017 | Medium | Dependency health | pyproject.toml:8
Lower-bound-only deps, seven-month-old lock, no update automation or audit. Effort: S
### F-018 | Medium | Dependency health | slop_studio/mcpb.py:55
`.mcpb` ships without `uv.lock`. Effort: S
### F-019 | Low | Dependency health | pyproject.toml:26
Unpinned git dependency for a dead extra; atproto is 0.0.x. Effort: S
### F-020 | Medium | Testing | .github/workflows/ci.yml:11
17 tests fail on Windows; CI is Ubuntu + Python 3.11 only. Effort: M
### F-021 | Low | Testing | pyproject.toml:32
No coverage measurement in CI; failure-reporting and Windows-name cases untested. Effort: S
### F-022 | Medium | Error handling | slop_studio/server.py:196
Managed ComfyUI output goes to DEVNULL. Effort: S
### F-023 | Low | Error handling | slop_studio/server.py:319
`shutdown` awaits process exit with no timeout. Effort: S
### F-024 | Medium | Documentation | slop_studio/server.py:608
Model-facing text names tools that do not exist (`check_job`, "ComfyClaude"). Effort: S
### F-025 | Medium | Documentation | manifest.json:50
Manifest and README drift: 11 vs 14 tools, 24 vs 36 templates, "signed", stale "Coming Soon", missing env vars. Effort: S
### F-026 | Low | Documentation | slop_studio/backends/router.py:296
32 "Story N.N" references and pointers to gitignored planning docs; stale docstrings. Effort: M
### F-027 | Low | Config and secrets | slop_studio/cli.py:139
No `auth` flow for Hugging Face / Civitai tokens. Effort: S
### F-028 | Low | Performance | slop_studio/backends/cloud.py:165
New HTTP client per request; outputs buffered in memory; image compression on the event loop. Effort: M
### F-029 | Low | CI/CD | .github/workflows/release-mcpb.yml:10
Release job runs no tests and does not check tag against version. Effort: S
### F-030 | Low | Dead code | slop_studio/sloppify.py:1
Unregistered sloppify module and extra, deprecated `check_job`, unused `LocalBackend` methods, validated-but-unused meta fields. Effort: S
### F-031 | Low | Maintainability | slop_studio/backends/local.py:44
Partner-node table and 36 template pairs are hand-maintained. Effort: M
### F-032 | Medium | Usability | slop_studio/models.py:399
`download_models` is one blocking call for up to 25 GB: no progress, no resume, partial left on cancel. Effort: M
### F-033 | Medium | Usability | slop_studio/backends/local.py:205
Unknown input names are silently dropped. Effort: S
### F-034 | Medium | Usability | slop_studio/config.py:128
Desktop mode edits templates inside the installed package. Effort: M
### F-035 | Low | Usability | slop_studio/cli.py:289
`build-mcpb` only works from a source checkout. Effort: S
### F-036 | Medium | Windows support | slop_studio/server.py:193
POSIX `shlex.split` strips backslashes from unquoted Windows paths. Effort: S
### F-037 | Medium | Windows support | slop_studio/process.py:141
`wmic` is gone on current Windows 11; orphan cleanup never fires. Effort: S
### F-038 | Low | Windows support | slop_studio/init.py:16
No Windows ComfyUI locations; `python3` placeholders. Effort: S
