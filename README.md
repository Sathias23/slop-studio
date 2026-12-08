# Slop Studio

MCP server for conversational image generation via ComfyUI. Generate images — and now 3D meshes — through natural conversation in Claude Code: describe what you want, and slop-studio handles template selection, job submission, polling, and output.

*slop-studio powers [@generatedhorror.bsky.social](https://bsky.app/profile/generatedhorror.bsky.social), my horror-themed AI art account.*

![Slop Studio](docs/image.png)

## Features

- Conversational image generation through Claude Code and Claude Desktop
- Ships forty starter templates spanning local and cloud backends — **FLUX 3 Image Klein** text-to-image and editing (local, 16 GB VRAM), Flux.2 Klein (local GGUF), Baidu's ERNIE-Image (local 8B DiT), **Krea 2 Turbo** (local 8-step distilled DiT, with its nine official style LoRAs and an image-style-reference variant), Ideogram 4.0 (local 9.3B open-weights, structured-JSON prompting), **Qwen-Image 2.1** text-to-image and instruction editing (local), Flux.2 Dev (cloud), Flux.2 Pro API (cloud), **FLUX 3 Image** API (cloud), Google's Gemini 3 Pro Image / "Nano Banana Pro" (cloud), Luma UNI-1 (cloud), **TRELLIS.2** and **Pixal3D** image-to-3D (local), and **Google Nano Banana 3** and **OpenAI GPT Image 2 and 2.5** (all run through your local ComfyUI via Comfy's partner-API proxy — no Comfy Cloud account subscription needed, just the API key)
- Image-to-3D: single reference image in, textured `.glb` mesh with PBR maps out
- Workflow template system with browsing, customization, and aspect ratios
- Pluggable execution backends — run locally via ComfyUI or on [Comfy Cloud](https://www.comfy.org/cloud); routing is per-template
- Automatic ComfyUI spawning and lifecycle management
- Job queuing and automatic polling
- Bluesky posting built in
- Claude Desktop one-click install via a signed `.mcpb` Desktop Extension
- Centralized credential management (`slop-studio auth`) for Bluesky and Comfy Cloud
- One-command project scaffolding (`slop-studio init`)

## Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) package manager
- ComfyUI running and accessible over HTTP (default: `http://localhost:8188`)

## Install

```bash
uv tool install git+https://github.com/Sathias23/slop-studio.git
```

This puts the `slop-studio` command on your PATH.

### Install from source

```bash
git clone https://github.com/Sathias23/slop-studio.git
cd slop-studio
uv tool install -e .
```

This installs `slop-studio` on your PATH from your local clone. Changes you make to the source take effect immediately.

## Quick Start

1. **Start ComfyUI** on your local machine or network (or [set up automatic launch](#automatic-comfyui-management)).

2. **Set up a project directory:**

   ```bash
   mkdir my-art && cd my-art
   slop-studio init
   ```

   This scaffolds the directory with starter templates, `.mcp.json` (MCP server config for Claude Code), a `/generate` slash command, and a `CLAUDE.md`.

3. **Open Claude Code** in the project directory and start creating. Use the `/generate` slash command or just ask Claude to make an image:

   ```
   /generate a sunset over mountains, cinematic lighting
   ```

   ```
   make me a horror-themed portrait of a haunted lighthouse
   ```

## Claude Desktop

slop-studio also works with the Claude Desktop app. Desktop uses a global config file instead of per-project `.mcp.json`.

### One-Click Install

Build the Desktop Extension package locally:

```bash
slop-studio build-mcpb
```

This creates a `slop-studio-*.mcpb` file in the current directory. Double-click it and Claude Desktop will prompt you for:

- **ComfyUI URL** — defaults to `http://localhost:8188`
- **ComfyUI Start Command** — leave blank if ComfyUI is already running, or enter the full command (e.g., `python /path/to/ComfyUI/main.py --port 8188`)
- **Output Directory** — where generated images are saved (defaults to `~/slop-studio/output`)

That's it — restart Claude Desktop and slop-studio tools are ready to use.

**Prerequisites for manual methods below:** Python 3.11+, ComfyUI installed, and `slop-studio` installed via `uv tool install git+https://github.com/Sathias23/slop-studio.git`.

### Automatic Setup

Generate the config snippet with auto-detected paths:

```bash
slop-studio desktop-config
```

Use `--copy` to copy it directly to your clipboard:

```bash
slop-studio desktop-config --copy
```

### Manual Setup

Add slop-studio to your `claude_desktop_config.json`. Open it from Claude Desktop via **Settings → Developer → Edit Config**, then add:

```json
{
  "mcpServers": {
    "slop-studio": {
      "command": "/path/to/slop-studio",
      "args": ["serve"],
      "env": {
        "COMFYUI_URL": "http://localhost:8188",
        "COMFYUI_START_CMD": "python /path/to/ComfyUI/main.py --port 8188",
        "SLOP_STUDIO_OUTPUT_DIR": "~/slop-studio/output"
      }
    }
  }
}
```

Replace `/path/to/slop-studio` with the output of `which slop-studio`. Replace the ComfyUI path with your actual installation.

**Environment variables:**

| Variable | Description |
|----------|-------------|
| `COMFYUI_URL` | ComfyUI server address (default: `http://localhost:8188`) |
| `COMFYUI_START_CMD` | Full command to launch ComfyUI. slop-studio will start/stop it automatically. |
| `SLOP_STUDIO_OUTPUT_DIR` | Where generated images are saved. Use an absolute path — Desktop doesn't have a project directory. |

### Code vs Desktop

| | Claude Code | Claude Desktop |
|---|---|---|
| Config file | `.mcp.json` (per-project) | `claude_desktop_config.json` (global) |
| Templates | Per-project `templates/` dir | Package-bundled defaults |
| Output | Per-project `output/` dir | `~/slop-studio/output` |
| Env vars | `.env` file or env block | `env` block in config only |
| Setup | `slop-studio init` | `slop-studio desktop-config` |

### Desktop Troubleshooting

**Tools don't appear after restart:** Verify the `command` path points to the actual `slop-studio` binary (run `which slop-studio` to check). Claude Desktop doesn't use your shell profile, so `uv` and other tools may not be on its PATH.

**ComfyUI not found:** Set `COMFYUI_START_CMD` to the full path to your ComfyUI's `main.py` with the Python executable. Use the absolute path — no `~` expansion.

**Images saved to wrong location:** Set `SLOP_STUDIO_OUTPUT_DIR` to an absolute path (e.g., `/Users/you/slop-studio/output`). Desktop doesn't have a project directory, so relative paths won't work.

## Credentials

`slop-studio auth` configures Bluesky and/or Comfy Cloud credentials and stores them in `~/.config/slop-studio/credentials.json` (mode 0600). The MCP server picks them up automatically — no per-project configuration needed.

```bash
slop-studio auth                 # interactive: prompts [b]luesky / [c]omfy-cloud / [a]ll
slop-studio auth --bluesky       # just Bluesky
slop-studio auth --comfy-cloud   # just Comfy Cloud
slop-studio auth --all           # both
```

Running `auth` **merges** into the existing file — configuring one service never clobbers the other. Existing entries for the selected service prompt a per-service overwrite confirmation.

- Create a Bluesky app password at [bsky.app](https://bsky.app) > Settings > App Passwords.
- Create a Comfy Cloud API key at [platform.comfy.org/profile/api-keys](https://platform.comfy.org/profile/api-keys) (shown once — copy it immediately). The same key is used for both Comfy Cloud submissions AND any **local** workflow that includes a Comfy partner-API node (OpenAI GPT Image 2 / 2.5, Nano Banana 3, Flux 2 Pro, Gemini / Nano Banana, etc.) — the node proxies upstream through Comfy's account-API infrastructure even when ComfyUI itself runs locally.

## CLI

```
slop-studio auth            Configure Bluesky and/or Comfy Cloud credentials
slop-studio init            Scaffold an art project directory
slop-studio serve           Launch the MCP server (used by .mcp.json)
slop-studio desktop-config  Generate Claude Desktop config snippet
slop-studio build-mcpb      Build .mcpb Desktop Extension package
```

## MCP Tools

| Tool | Description |
|------|-------------|
| `list_templates` | Browse available workflow templates |
| `get_template` | Inspect inputs and aspect ratios for a template |
| `queue_prompt` | Submit a generation job |
| `check_next_job` | Poll multiple jobs for completion |
| `get_image` | Retrieve the output path (image or `.glb` mesh) with inline thumbnail for images |
| `open_gallery` | Open output(s) — single opens in OS viewer, multiple opens HTML gallery |
| `open_comfy_cloud_portal` | Open the Comfy Cloud billing/account portal in the default browser |
| `post_to_bluesky` | Post image(s) to Bluesky with text and hashtags |
| `add_template` | Register a new ComfyUI workflow |
| `update_template` | Update an existing template |
| `delete_template` | Remove a template |

## Comfy Cloud

slop-studio can route generation to [Comfy Cloud](https://www.comfy.org/cloud) instead of a local ComfyUI. Cloud submissions use the same workflow JSON, the same template files, and the same MCP tools — only routing differs.

### Get an API key

Visit [platform.comfy.org/profile/api-keys](https://platform.comfy.org/profile/api-keys) and generate a key. Keys are shown **once** — copy it immediately. An active paid subscription is required to run workflows.

### Configure the key

**Option A — environment variable (recommended):**

For **Claude Code**, add to your project's `.env`:

```
COMFY_CLOUD_API_KEY=comfy_xxxxxxxxxxxx
```

For **Claude Desktop**, add to the `env` block in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "slop-studio": {
      "env": {
        "COMFY_CLOUD_API_KEY": "comfy_xxxxxxxxxxxx"
      }
    }
  }
}
```

**Option B — central credentials file:**

Run `slop-studio auth --comfy-cloud` (or `--all` to configure Bluesky at the same time) and paste the key when prompted. The value lands in `~/.config/slop-studio/credentials.json`:

```json
{
  "bluesky": { "handle": "...", "app_password": "..." },
  "comfy_cloud": { "api_key": "comfy_xxxxxxxxxxxx" }
}
```

`auth` merges into the file, so configuring Comfy Cloud never overwrites your Bluesky block (and vice-versa).

When both the env var and `credentials.json` are set, the env var wins.

### Route submissions to cloud

Two levers, evaluated in order:

1. **Per-template:** set `"backend": "cloud"` in a template's `.meta.json`. That template always routes to cloud. Tag with `"backend": "local"` to lock to local, or `"backend": "either"` to defer to the default.
2. **Global default:** set `SLOP_STUDIO_DEFAULT_BACKEND=cloud` to route every `"either"`-tagged or unlabelled template through cloud.

### Worked example

Every `api_*` template and `image_flux2*` variant ships pre-tagged with `"backend": "cloud"`, so once your key is configured there's nothing else to do:

```bash
# In your project's .env
echo "COMFY_CLOUD_API_KEY=comfy_xxxxxxxxxxxx" >> .env
```

Then, from Claude Code:

```
/generate edit this photo to add a pale yellow knitted beanie with a white patch reading FLUX.2 COMFY
```

Claude picks the cloud-tagged `image_flux2` template, calls `queue_prompt`, and the router forwards to Comfy Cloud because of the template's `backend` field. Nano Banana Pro and Flux.2 Pro templates behave the same way.

### When things go wrong

Four cloud-specific error codes may come back from `queue_prompt`:

| Error | What it means | What to do |
|-------|---------------|------------|
| `auth_failed` | API key missing, invalid, or unregistered | Check `COMFY_CLOUD_API_KEY`; regenerate at the portal |
| `no_credits` | Account has 0 credits for this run | Call `open_comfy_cloud_portal` to top up |
| `account_issue` | Billing, subscription, or account problem | Call `open_comfy_cloud_portal` to resolve |
| `rate_limited` | Exceeded the plan tier's concurrent-job cap | Wait and retry; plan tiers: Free/Standard=1, Creator=3, Pro=5 |

The `open_comfy_cloud_portal` MCP tool opens `https://platform.comfy.org/` in your default browser — no auth, no config, just a shortcut so Claude can offer "click here to fix" in the conversation.

See [docs/comfy-cloud-integration.md](docs/comfy-cloud-integration.md) for the architectural overview.

## Templates

Workflow templates live in `templates/` as `.json` + `.meta.json` pairs. Forty starter templates ship with every project, spanning both backends:

**Local — GGUF models on your GPU (Flux.2 Klein, 16 GB VRAM):**

- **flux2_klein** — fast single-pass generation (~30s), 9 aspect ratios
- **flux2_klein_ultrawide** — 3440x1440 wallpapers with 4x upscale (~60s)
- **flux2_klein_edit** — multi-reference image editing with style/content transfer (~60s)

**Local — full-size DiT models on your GPU (ERNIE-Image, ~24 GB VRAM):**

- **image_ernie** — Baidu's ERNIE-Image 8B DiT (Apache-2.0); precise text rendering, built-in prompt enhancement (~60s); 9 aspect ratios
- **image_ernie_turbo** — DMD/RL-distilled 8-step variant (~30s, ~2× faster than standard); 9 aspect ratios

**Local — Krea 2 Turbo (8-step distilled DiT; ~13 GB checkpoint + 5 GB encoder, 16 GB VRAM):**

- **image_krea2_turbo_t2i** — Krea 2 Turbo text-to-image (~20s). Nine official style LoRAs behind a single `style` input (`darkbrush`, `dotmatrix`, `kidsdrawing`, `neondrip`, `rainywindow`, `retroanime`, `softwatercolor`, `sunsetblur`, `vintagetarot`) — picking one loads the LoRA, routes the sampler through it, and appends the LoRA's trigger word to your prompt, which the editor's CustomCombo node does in the UI but cannot do over the API. `style: "none"` (the default) runs the bare checkpoint and needs none of the LoRA files.
- **image_krea2_turbo_style_reference** — one reference image plus a prompt, generating in the reference's style via ostris's `krea2_style_reference` LoRA and the INT8 checkpoint (~25s). Shares the Qwen3-VL encoder and Qwen-Image VAE with the text-to-image template, so adding it to an existing Krea 2 setup costs one checkpoint and one LoRA.

Both size their output through a `ResolutionSelector`: `aspect_ratio` picks the shape (8 ratios, 1:1 through 21:9) and a `resolution` input the megapixel budget — `1k`, `1.5k` or `2k`, stopping at 2 MP because Krea 2 is only trained for 1K–2K. Both also accept an optional `seed` for reproducing an earlier generation, and `lora_strength`. The in-workflow LLM prompt-enhancement pass that the upstream templates enable by default is removed: Claude writes the prompt, and a second model silently rewriting it before generation is not wanted. Run `download_models` first — the text-to-image template declares all nine LoRAs (~470 MB each) alongside the checkpoint.

**Local — Ideogram 4.0 (9.3B open-weights DiT, structured-JSON prompting; heavy — two fp8 checkpoints + 8B encoder):**

- **image_ideogram4_t2i** — Ideogram 4.0 text-to-image. Takes a **structured JSON prompt** (scene summary, style block, hex color palettes, and per-element bounding boxes `[y_min, x_min, y_max, x_max]` on a 0–1000 grid) rather than plain text, for precise layout, palette control, and readable in-image text. Asymmetric CFG over a conditional + unconditional UNET pair; Default preset (20 `res_multistep` steps); 7 aspect ratios. The model carries its own baked-in safety filter — blocked results come from Ideogram's weights, not ComfyUI.

**Local — Qwen-Image 2.1 text-to-image and instruction editing (int8 diffusion model + Qwen3-VL 8B encoder; ~25.5 GB of model downloads):**

- **image_qwen_image_2_1_t2i** — text-to-image with native output up to 2K; 8 aspect ratios and a `resolution` enum (`1mp` / `2mp` / `4mp`) driving a `ResolutionSelector`, plus optional `steps`.
- **image_qwen_image_2_1_edit_1img** — edit one image from a text instruction; refer to it as `<image1>` in the prompt.
- **image_qwen_image_2_1_edit_2img** — two references (`<image1>`, `<image2>`) for try-on, object/style transfer and compositing.

All three share the same three model files and run 25 euler steps at cfg 1, with an optional `seed`. The edit templates sit behind `QwenImage21Cache` and size the output to the first image — no aspect ratios — with an optional reference `resolution` (default 1024; `0` keeps references at native size at a VRAM cost). Run `check_requirements` / `download_models` first. Weights are under the Qwen research license.

**Local — FLUX 3 Image Klein (5.6B open weights, int8; ~17.7 GB of model downloads, fits 16 GB VRAM):**

- **image_flux3_klein_distilled_t2i** — text-to-image on the step-distilled checkpoint: 16 steps at cfg 1, the everyday choice.
- **image_flux3_klein_distilled_edit_1img / _2img** — edit one image, or compose from two, from a text instruction; refer to the inputs as `<ref_image_0>` / `<ref_image_1>`.
- **image_flux3_klein_base_t2i** — text-to-image on the undistilled base checkpoint: 50 steps at cfg 3.5, several times slower. BFL ships it for fine-tuning and research; exposes `cfg` and `negative_prompt`.
- **image_flux3_klein_base_edit_1img / _2img** — the same edits on the base checkpoint (cfg 3.5; the official template runs it at cfg 1).

Black Forest Labs' open-weights FLUX 3 model (October 2026), converted from ComfyUI's official templates. All six share the Qwen3-VL 4B int8 text encoder, the Flux 2 VAE and BFL's Qwen3.5 9B prompt upsampler. ComfyUI loads them one at a time, so they fit a 16 GB card. The upsampler rewrites your prompt into the detailed caption the model was trained on, and in edits it sees the reference images too. It is on by default because BFL says short prompts give generic output without it; `prompt_upsampling: "off"` sends your text verbatim and skips loading it. Text-to-image sizes the output with a `ResolutionSelector` (8 aspect ratios, `resolution` `1mp` / `2mp` / `4mp`). Edits follow image 1's aspect ratio, sized by `reference_megapixels` (default 1.0). Every template takes optional `steps` and `seed`. Needs ComfyUI 0.41.0 or newer. The weights are gated under the FLUX Kommunity License (free commercial use only under US$5M revenue): accept it at [black-forest-labs/flux-3-image-klein-comfy](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy) and set `HF_TOKEN` before `download_models`.

**Local — FLUX 3 Image Klein Mix (Flux3 Steer pack; ~15 GB of model downloads, fits 16 GB VRAM):**

- **image_flux3_klein_distilled_mix2** — Flux3 Mix: one image from two captions of one scene (`prompt_1`, `prompt_2`), mixed position by position at weights 1 - `t` and `t`, such as a figure that is two subjects at once. Optional `t` takes one number from 0 to 1 with at most two decimals, default 0.5, the even mix and the only value the blind rounds tested; 0 and 1 are not mixes (0 renders `prompt_1` alone). Needs the Flux3 Steer pack (`comfyui-flux3-steer`) loaded in ComfyUI 0.45.0 (commit `b894a86`), the version the pack is pinned to. Write the two captions with the same framing, setting, lighting and style words in the same order, changing only the subject phrase; about 40 words each, no `[[ ]]`. Runs the Generated Horror blind rounds' settings: the Qwen3-VL 4B bf16 encoder, no upsampler, 16 steps, 1024x1024 only, optional `seed`. It declares BFL's `flux2-vae.safetensors` (the file the rounds loaded); an existing file of that name is kept.

`download_models` fetches the weights only, not the pack's nodes (`Flux3EncodeMarked`, `Flux3Values`, `Flux3Mix`). The Flux3 Steer pack is not publicly released yet. If you have a copy, clone it (or link it with a junction or symlink) into ComfyUI's `custom_nodes` folder as `comfyui-flux3-steer`, then restart ComfyUI: custom nodes load only at startup.

**Local — image-to-3D (TRELLIS.2 / Pixal3D; ~9-10 GB of model downloads each, 24 GB VRAM recommended):**

- **image_to_3d_trellis2** — Microsoft's TRELLIS.2. One reference image in, one textured `.glb` out with PBR maps (base colour, metallic, roughness, ambient occlusion, normal). BiRefNet strips the background, DINOv3 conditions a three-stage sparse-voxel sample (structure → shape → cascade upsample to 1536), then the mesh is remeshed, decimated, UV-unwrapped and baked. No text prompt.
- **image_to_3d_pixal3d** — Pixal3D, sharing TRELLIS.2's sampling stages, VAEs and DINOv3 encoder but conditioning on projection-aware features: MoGe-2 estimates the photo's field of view so the mesh tracks the input's perspective more closely. Same `.glb` + PBR output.

Both accept optional `shape_resolution` (1024–2048), `texture_resolution` and `face_count` inputs, take 4–8 minutes on a 24 GB GPU, and have no aspect ratios — output geometry, not a canvas. Run `check_requirements` / `download_models` first; the weights are large. Retrieve the result with `get_image` and view it with `open_gallery`.

**Local — partner-API nodes (requires `COMFY_CLOUD_API_KEY`; no VRAM used, node proxies upstream):**

- **api_openai_gpt_image_2_t2i** — OpenAI GPT Image 2 text-to-image; 10 aspect ratios
- **api_openai_gpt_image_2_image_edit** — OpenAI GPT Image 2 single-reference edit; 10 aspect ratios
- **api_openai_gpt_image_2_5_t2i** — OpenAI GPT Image 2.5 text-to-image; 10 aspect ratios
- **api_openai_gpt_image_2_5_edit_1img / _2img** — OpenAI GPT Image 2.5 edit with one / two reference images; 10 aspect ratios each

The GPT Image 2.5 templates need ComfyUI v0.35.0 or newer (the `OpenAIGPTImageNodeV2` node). Each takes optional `model` (`flare`, the fast default, or `sunburst`, slower and more precise), `quality` (`low` / `medium` / `high` / `xhigh` / `max`, default `high`) and `background` (`auto` / `opaque` / `transparent`) inputs. `aspect_ratio` sets an exact custom size of about 1–1.6 MP (1:1 = 1024x1024, 16:9 = 1536x864); leave it out and the model chooses.

- **api_nano_banana_3_t2i** — Google Nano Banana 3 (`gemini-nano-banana-3`) text-to-image; 14 aspect ratios
- **api_nano_banana_3_edit_1img / _2img** — Nano Banana 3 edit or composite with one / two reference images; 14 aspect ratios each

The Nano Banana 3 templates need ComfyUI v0.47.5 or newer (the `GeminiNanoBanana3` node). Comfy Cloud is still on v0.47.4 without the node, so they route through your local ComfyUI for now. Each takes optional `resolution` (`1K` default, `2K`, `4K`, `8K`; Comfy prices them at about $0.05 / $0.07 / $0.16 / $0.49 per image), `background` (`auto` / `opaque` / `transparent`) and `thinking` (`minimal` / `medium` / `high`, default `medium`; medium adds about $0.01 per image and high about $0.02) inputs. `aspect_ratio` ranges from 8:1 to 1:8; leave it out and the model chooses, or for edits follows the first reference image.

**Cloud (Comfy Cloud; requires `COMFY_CLOUD_API_KEY`):**

- **image_flux2** — Flux.2 Dev single-reference image edit
- **image_flux2_text_to_image** — Flux.2 Dev text-to-image
- **api_flux2_pro_1img / _2img / _4img** — Flux.2 Pro API (Black Forest Labs), one / two / four reference images; 7 aspect ratios each
- **api_flux3_image_t2i / _edit_1img / _edit_2img** — FLUX 3 Image API (Black Forest Labs' closed flagship), text-to-image and edits with one / two references (`image 1`, `image 2` in the prompt); 15 aspect ratios (omit it to let the model pick or follow image 1), optional `resolution` (`0.75K` to `4K`, default `1K`, billed per tier) and `grounding` (web/image search, default `on`)
- **api_nano_banana_pro_text_to_image / _1img / _2img** — Google Gemini 3 Pro Image ("Nano Banana Pro"); 10 aspect ratios each
- **api_luma_uni_1_image_create** — Luma UNI-1 (reasoning-and-generation image model); 9 aspect ratios

Cloud templates don't touch local VRAM — the partner-API nodes run upstream at BFL and Google. The GPT Image 2 variants are tagged `backend: "local"` (submissions go through your local ComfyUI) but the actual generation happens at OpenAI via Comfy's partner-API proxy — your GPU stays idle. Comfy Cloud doesn't yet ship the gpt-image-2 model, so local-routed is the only option today. Add your own by exporting a workflow from ComfyUI's browser UI and calling `add_template`.

## Configuration

| Environment Variable | Default | Description |
|---------------------|---------|-------------|
| `COMFYUI_URL` | `http://localhost:8188` | ComfyUI server address |
| `COMFYUI_START_CMD` | — | Command to launch ComfyUI (e.g. `python /path/to/ComfyUI/main.py --port 8188`). When set, slop-studio starts and stops ComfyUI automatically. |
| `COMFYUI_START_TIMEOUT` | `120` | Seconds to wait for ComfyUI to become ready after launch |
| `SLOP_STUDIO_TEMPLATES_DIR` | `./templates` | Template directory |
| `SLOP_STUDIO_OUTPUT_DIR` | `~/slop-studio/output` | Output directory |
| `COMFY_CLOUD_API_KEY` | — | Comfy Cloud API key. Overrides `credentials.json`. Get one at [platform.comfy.org/profile/api-keys](https://platform.comfy.org/profile/api-keys). |
| `COMFY_CLOUD_URL` | `https://cloud.comfy.org` | Comfy Cloud API base URL. Only override for testing or a self-hosted mirror. |
| `SLOP_STUDIO_DEFAULT_BACKEND` | `local` | Routes `queue_prompt` submissions when a template doesn't declare its own `backend`. `"local"` or `"cloud"`. |
| `BSKY_HANDLE` | — | Bluesky handle (overrides central config) |
| `BSKY_APP_PASSWORD` | — | Bluesky app password (overrides central config) |

Environment variables take precedence over `slop-studio auth` credentials. A project-level `.env` file is also supported.

## Automatic ComfyUI Management

By default, slop-studio expects ComfyUI to already be running. Set `COMFYUI_START_CMD` in your project's `.env` to have slop-studio manage ComfyUI's lifecycle automatically:

```
COMFYUI_START_CMD=/path/to/venv/bin/python /path/to/ComfyUI/main.py
```

**How it works:**

- **On startup:** slop-studio checks if ComfyUI is already reachable. If it is, it connects to the existing instance. If not, it launches ComfyUI as a child process and polls until it's ready (up to `COMFYUI_START_TIMEOUT` seconds).
- **On shutdown:** When you exit Claude Code or restart the MCP server, slop-studio sends SIGTERM to ComfyUI and waits for a clean exit. If ComfyUI doesn't stop within 10 seconds, it's forcefully killed.
- **Already running:** If ComfyUI is already running when slop-studio starts, it skips the launch and connects to the existing instance. It won't shut down an instance it didn't start.

> **Note:** Point `COMFYUI_START_CMD` at Python directly (not the `comfy` CLI), so slop-studio can manage the process lifecycle cleanly.

## Image Viewing

slop-studio can open generated output directly from the conversation.

- **`open_gallery`** accepts a single path or a list. One file opens directly in the OS default viewer (Preview on macOS, etc.). Multiple files generate a lightweight HTML page with a dark grid layout and lightbox, then open it in your browser — useful for comparing generations side by side.

Paths are validated against an allowlist of extensions and must reside inside the configured output directory: images (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.bmp`, `.tiff`) and 3D meshes (`.glb`, `.gltf`, `.obj`, `.stl`, `.ply`, `.fbx`, `.usdz`). Meshes can't be drawn inline without pulling a WebGL viewer off a CDN, so in the HTML gallery they appear as a labelled card that opens the mesh file when clicked; a single mesh goes straight to your OS 3D viewer.

![Gallery View](docs/gallery.png)

## Key Files

If you're reviewing the code before installing — here are the important files:

| File | What it does |
|------|-------------|
| [`slop_studio/server.py`](slop_studio/server.py) | MCP tool definitions — all tool handlers including `open_gallery` |
| [`slop_studio/backends/router.py`](slop_studio/backends/router.py) | Dispatches each submission to the right backend, partitions `check_next_job` batches by backend, and re-prefixes prompt_ids on egress |
| [`slop_studio/backends/local.py`](slop_studio/backends/local.py) | Local ComfyUI HTTP client — job submission, polling, image retrieval, input injection |
| [`slop_studio/backends/cloud.py`](slop_studio/backends/cloud.py) | Comfy Cloud REST client — auth-stripping on signed-URL redirects, error taxonomy, partner-API-node key forwarding |
| [`slop_studio/templates.py`](slop_studio/templates.py) | Template CRUD + meta validation |
| [`slop_studio/process.py`](slop_studio/process.py) | Cross-platform process management — start/stop/cleanup of ComfyUI |
| [`slop_studio/config.py`](slop_studio/config.py) | Configuration resolution — env vars, config.toml, defaults |
| [`slop_studio/gallery.py`](slop_studio/gallery.py) | HTML gallery generator |
| [`slop_studio/mcpb.py`](slop_studio/mcpb.py) | MCPB Desktop Extension builder |
| [`manifest.json`](manifest.json) | Desktop Extension manifest — declares tools, user config, and server entry point |

## Coming Soon

- More workflow templates (SDXL, video, inpainting, LoRA stacks)
- Inline mesh preview (turntable render) for image-to-3D outputs
- Model downloading and management tools
- The Sloppifier — token and prompt manipulation tools
- Claude Code personas and lore system
- ComfyUI auto-restart on mid-session crash

## Troubleshooting

**ComfyUI not starting automatically:** slop-studio will launch ComfyUI for you when `COMFYUI_START_CMD` is configured, but this isn't bulletproof on every setup. If you run into issues, start ComfyUI manually before opening Claude Code or Claude Desktop — slop-studio will detect the running instance and connect to it.

## Development

```bash
git clone https://github.com/Sathias23/slop-studio.git
cd slop-studio
uv sync
uv run python -m pytest
```
