# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `check_next_job` now accepts local and cloud prompt IDs together. It polls both backends concurrently under one wait window and preserves input order within `completed`, `failed` and `remaining` (#35).
- **Google Nano Banana 3 starter templates**: `api_nano_banana_3_t2i`, `api_nano_banana_3_edit_1img` and `api_nano_banana_3_edit_2img`, all `backend: "local"`, built on the `GeminiNanoBanana3` partner node that ComfyUI v0.47.5 added on release day (Google model `gemini-nano-banana-3`). They're based on ComfyUI's official `api_nano_banana_pro_3_t2i` and `api_nano_banana_pro_3_image_edit` templates. Comfy Cloud runs v0.47.4 and doesn't have the node yet, so they route through the local ComfyUI and bill the Comfy account through `extra_data.api_key_comfy_org`; `GeminiNanoBanana3` joins `PARTNER_API_CLASS_LABELS` for that reason. The node's `resolution` input is a dynamic combo, so the aspect ratio goes out as the dotted `resolution.aspect_ratio` key. All 14 of the node's fixed ratios (8:1 to 1:8) are offered, and an omitted `aspect_ratio` leaves it on `auto`. There are three optional enum inputs. `resolution` takes `1K` (the default), `2K`, `4K` or `8K`. `background` takes `auto`, `opaque` or `transparent`, which saves an RGBA PNG. `thinking` takes `minimal`, `medium` (the default) or `high`. The seed isn't exposed because the node ignores it. Each edit template wires one or two of the node's 14 reference slots. Total shipped starters now forty.
- **SDXL 1.0 base + refiner starter template**: `image_sdxl_base_refiner_t2i`, `backend: "local"`, rebuilt from the Searge SDXL workflow with core nodes. The base model runs the first 80% of the steps and the refiner the rest; `refiner_percent` (0 to 90) moves the handover. One prompt, seed, step count and cfg each feed both stages through `PrimitiveStringMultiline`, `SeedNode`, `PrimitiveInt` and `PrimitiveFloat`, and `ComfyMathExpression` works out the handover step. Also takes `negative_prompt`, `seed`, `steps`, `cfg` and `sampler`. `model_requirements` declares three ungated Stability AI files with sha256 and size (~13.3 GB). Needs ComfyUI 0.27.0 or newer. Total shipped starters now forty-one.

## [0.6.0] - 2026-11-29

Projects set up with `slop-studio init` before this release keep their earlier copies of the starter templates, so they still have the Klein download links that 404 and no Mix template. Re-run `slop-studio init` in the project to refresh them; it overwrites every starter file of the same name, so copy any starter you edited under a new name first.

### Added

- **FLUX 3 Image Klein starter templates** — `image_flux3_klein_distilled_t2i`, `image_flux3_klein_distilled_edit_1img`, `image_flux3_klein_distilled_edit_2img`, `image_flux3_klein_base_t2i`, `image_flux3_klein_base_edit_1img` and `image_flux3_klein_base_edit_2img`, all `backend: "local"`, converted from ComfyUI's official `image_flux3_klein_{,distilled_}{t2i,image_edit}` templates (ComfyUI 0.41.0+) for Black Forest Labs' 5.6B open-weights model. They load the int8-convrot checkpoints (`flux3_image_klein_sd_*` step-distilled, 16 euler/simple steps at cfg 1; `flux3_image_klein_base_*` undistilled, 50 steps at cfg 3.5), the Qwen3-VL 4B int8 encoder (`CLIPLoader` type `flux3`) and the Flux 2 VAE. ComfyUI loads them one at a time, so they fit 16 GB VRAM. BFL's Qwen3.5 9B prompt upsampler (`TextGenerate` with the official system prompts, verbatim) sits behind a lazy `ComfySwitchNode` exposed as a `prompt_upsampling` enum, default `on` per BFL's guidance; `off` encodes the prompt verbatim and never loads the upsampler. The text-to-image subgraph is flattened, and its output is sized by a `ResolutionSelector` (8 aspect ratios via `field_map`, `resolution` enum `1mp` / `2mp` / `4mp`). The edit templates feed one or two references (`<ref_image_0>`, `<ref_image_1>`) to `ReferenceMultiLatent`, whose empty latent sizes the output to image 1 (`reference_megapixels`, default 1.0), and also to the upsampler through `BatchImagesNode`. The official templates' bounding-box layout branch, `ImageCompare` and `PreviewAny` nodes are dropped. The official edit templates ship their upsampler system prompt with an extra layer of JSON escaping (literal `\n\n` and `\"`), so the edit templates decode that layer and the upsampler gets real paragraph breaks and quotes, as the text-to-image prompt already does. One deliberate deviation: the base edit templates run at cfg 3.5, which BFL's model card recommends for the base checkpoint; the official edit template uses cfg 1. `model_requirements` points the four BFL files at the gated `black-forest-labs/flux-3-image-klein-comfy` repo with `auth: "huggingface"` and exact `size_bytes`. The VAE reuses the Ideogram 4 starter's Comfy-Org entry, so an existing download is picked up.
- **FLUX 3 Image API starter templates** — `api_flux3_image_t2i`, `api_flux3_image_edit_1img` and `api_flux3_image_edit_2img`, `backend: "cloud"`, built on the `Flux3ImageNode` partner node (ComfyUI 0.38.2+) for BFL's closed flagship. Optional enum inputs are `resolution` (`0.75K` / `1K` / `1.5K` / `2K` / `4K`, default `1K` as in the official template, billed per tier) and `grounding` (web and image search, default `on`). `aspect_ratio` covers the node's 15 fixed ratios, and omitting it leaves `auto`. The seed is not exposed because FLUX 3 picks its own. `Flux3ImageNode` joins `PARTNER_API_CLASS_LABELS` so the templates also work if routed through a local ComfyUI. Total shipped starters now thirty-six.
- **FLUX 3 Image Klein Mix starter template** — `image_flux3_klein_distilled_mix2`, `backend: "local"`: Flux3 Mix from the Flux3 Steer pack (`comfyui-flux3-steer`) on the step-distilled Klein checkpoint. Two required captions of one scene, `prompt_1` and `prompt_2`, are each encoded verbatim by `Flux3EncodeMarked` (no prompt upsampler) and mixed position by position by `Flux3Mix`, with `Flux3Values` (`mix2`) giving weights 1 - t and t. Optional `t` (a number input: 0 to 1, at most two decimals, default 0.5) is written to `Flux3Values`' `values` as one string; 0.5 is the even mix and the only value the Generated Horror blind rounds tested, and 0 and 1 are not mixes (0 renders `prompt_1` alone, 1 renders `prompt_2`'s encoding with `prompt_1`'s metadata). The graph is the pack's `horror-mix-strip` workflow cut to its single-cell path, node ids kept: Qwen3-VL 4B bf16 encoder, 16 euler/simple steps at cfg 1, 1024x1024 (`1:1` only, no `steps` input), optional `seed` and `t`. Its descriptions carry the caption-writing rules (same framing, setting, lighting and style words in the same order, only the subject phrase changed; about 40 words each, close in length; both must pad to one length, always true at 72 prompt tokens or fewer; no `[[` or `]]`) and the untested settings. It needs the pack loaded and ComfyUI 0.45.0 (`b894a86`), the version the pack is pinned to. `model_requirements` declares three files from the gated `black-forest-labs/flux-3-image-klein-comfy` repo with `auth: "huggingface"`: the diffusion model from BFL's `flux3-image-klein-int8-convrot.safetensors`, saved under the `flux3_image_klein_sd_int8_convrot.safetensors` name the graph loads; the bf16 encoder with its sha256 and size; and BFL's `flux2-vae.safetensors` (sha256 `868fe7b3…`), the file the rounds loaded. The other Klein templates declare Comfy-Org's VAE under the same name; presence goes by filename, so an existing VAE is kept. On an RTX 4080, round 3's `clown-alien-barn` set at seed 101 reproduces the round's recorded decoded-pixel hash. Total shipped starters now thirty-seven.
- **Number template inputs** — an input may declare `"input_type": "number"` with `minimum`, `maximum`, optional `decimals`, optional `default` and optional `as_string`. `queue_prompt` accepts an `int`/`float` or a string holding one plain decimal, and refuses anything out of range, with too many decimal places, or not a single number (a list such as `"0.25, 0.75"`, an exponent, words, `true`, `NaN`, infinity) with `invalid_inputs` naming the allowed range, before any image upload or `/prompt` POST, on both the local and the cloud path. With `as_string` the value is written as plain decimal text (`"0.37"`), otherwise as an `int` or `float`; an omitted input takes its `default`. `add_template` / `update_template` and the starter canary validate the declaration (numeric bounds with `minimum <= maximum`, non-negative integer `decimals`, boolean `as_string`, an in-range `default`). The Mix template's `t` is the only starter number input.

### Changed

- **Clearer errors for a missing custom node pack and a node exception** — when ComfyUI rejects a local workflow with `missing_node_type`, `queue_prompt` no longer returns the raw 400 body cut at 500 characters. It returns `invalid_workflow` naming the unknown class and its node and, for a class from a known pack, every class the workflow uses from that pack and the pack itself, with how to install it: "ComfyUI has no node class 'Flux3EncodeMarked' (node #4). This workflow uses Flux3EncodeMarked, Flux3Mix, Flux3Values from the Flux3 Steer pack (comfyui-flux3-steer): install it under ComfyUI's custom_nodes and restart ComfyUI so it loads." ComfyUI reports only the first unknown class, so the others come from a new `CUSTOM_NODE_PACKS` table; an unknown class from no listed pack is named with its node id. When any node raises during a run (such as a pack refusing its input), `check_job`, `get_image` and `check_next_job` now return `Job failed in node #N (Class): ExcType: <message>` with the node's full message, untruncated, so a pack's `Fix:` hint is no longer cut away; `check_next_job` reports such a failure on the first poll instead of after three, because a failed history entry does not change on a later poll, and its `failed` entries now carry `error_type: "generation_failed"` and `retry_suggested: false`. Other rejection bodies and execution errors without an `exception_message` keep their previous text. The `errors` module docstring now lists `generation_failed` as terminal, as the code always treated it.

### Fixed

- **FLUX 3 Image Klein downloads 404'd** — the six `image_flux3_klein_{distilled,base}_{t2i,edit_1img,edit_2img}` starters pointed their diffusion-model `url` at `flux3_image_klein_sd_int8_convrot.safetensors` and `flux3_image_klein_base_int8_convrot.safetensors`, names that don't exist in the gated `black-forest-labs/flux-3-image-klein-comfy` repo, so `download_models` failed with a 404. They now point at BFL's `flux3-image-klein-int8-convrot.safetensors` and `flux3-image-klein-base-int8-convrot.safetensors`, as the Mix template already does. Each `filename` is unchanged, so downloads still save under the name the graph loads and files already installed still count as present. A new network test, skipped without `HF_TOKEN`, checks that every black-forest-labs Hugging Face URL a starter declares names a file in that repo.

## [0.5.9] - 2026-10-12

### Added

- **OpenAI GPT Image 2.5 starter templates** — `api_openai_gpt_image_2_5_t2i`, `api_openai_gpt_image_2_5_edit_1img` and `api_openai_gpt_image_2_5_edit_2img`, all `backend: "local"`, built on `OpenAIGPTImageNodeV2` (ComfyUI v0.35.0+), the node ComfyUI added for GPT Image 2.5; the `OpenAIGPTImage1` node the GPT Image 2 templates use is deprecated upstream and never offered the 2.5 models. The V2 node's `model` input is a dynamic combo, so its per-model settings travel in API format as dotted siblings (`model.size`, `model.quality`, `model.background`, `model.images.image_N`), which the existing node/field injection writes as plain keys. Three optional enum inputs: `model` (`flare`, the fast default, or `sunburst`, slower and more precise; both share one settings layout so switching needs no other changes), `quality` (`low` through `max`, default `high`) and `background` (`auto` / `opaque` / `transparent` — the node keeps the alpha channel, so a transparent result saves as an RGBA PNG). `aspect_ratio` now sets an exact size instead of collapsing onto three presets: each of the 10 labels maps to `model.size: "Custom"` plus a width and height of about 1–1.6 MP that satisfy OpenAI's custom-size rules (multiples of 16, ratio at most 3:1, 655,360–8,294,400 pixels); omitting it leaves the node on `auto`. The seed is not exposed, because OpenAI's backend ignores it. `OpenAIGPTImageNodeV2` joins `PARTNER_API_CLASS_LABELS`; without it, local submissions would leave out `extra_data.api_key_comfy_org` and fail with a 403 at execution. Total shipped starters now twenty-seven.
- **Qwen-Image 2.1 text-to-image starter template** — `image_qwen_image_2_1_t2i`, `backend: "local"`, converted from ComfyUI's official `image_qwen_image_2_1_t2i` template: `TextEncodeQwenImage21` with no reference images, `EmptyLatentImage` sized by a `ResolutionSelector` (multiples of 32), 25 euler/simple steps at cfg 1, no `QwenImage21Cache` (as upstream). 8 aspect ratios via `field_map`, a `resolution` enum (`1mp` / `2mp` / `4mp` — 4 MP is the model's native 2048x2048), and optional `steps`, `seed` and `negative_prompt`. One deviation: it loads the bf16 Qwen3-VL encoder instead of the official int8 one, so all three Qwen-Image 2.1 templates share one set of `model_requirements` and installing any of them covers the rest. Total shipped starters now twenty-four.
- **Qwen-Image 2.1 image-edit starter templates** — `image_qwen_image_2_1_edit_1img` and `image_qwen_image_2_1_edit_2img`, both `backend: "local"`, converted from ComfyUI's official `image_qwen_image_2_1_image_edit` template. Split by reference count (as with the `api_flux2_pro_*img` family) because image inputs can't be optional — an unfilled `LoadImage` would point at a file that doesn't exist. Pipeline: `qwen_image_2.1_int8_convrot` behind `QwenImage21Cache`, Qwen3-VL 8B bf16 encoder (`type: "qwen_image"`), Qwen-Image 2.1 VAE, 25 euler/simple steps at cfg 1; `TextEncodeQwenImage21` takes the references on its autogrow `images.image_N` slots and emits positive, negative and the sampling latent (sized to the first image, so there are no `aspect_ratios`). The official template's unused text-to-image branch (`ResolutionSelector` → `EmptyLatentImage` → switch) and its `ImageCompare` preview are dropped, and `SaveImageAdvanced` becomes plain `SaveImage`. One deliberate deviation: reference `resolution` defaults to 1024 (the node's own default) rather than the template's `0` (native size), which can exhaust VRAM on a phone-sized photo; it is exposed as an optional input alongside `negative_prompt` and `seed`. `model_requirements` declares all three downloads from `Comfy-Org/Qwen-Image-2.1` with exact `size_bytes` (~25.5 GB; the encoder alone is 17.5 GB) for `check_requirements` / `download_models`.

### Fixed

- **CLI crash on legacy Windows consoles** — consoles on a legacy code page such as cp1252 can't encode characters like `✓`, so `slop-studio init` and other commands died with `UnicodeEncodeError` partway through their output. `main()` now reconfigures stdout and stderr with `errors="replace"`, so those characters print as `?` instead.
- **`slop-studio init` path prompts on EOF** — some terminal wrappers (ConPTY, CI runners, Claude Code's `!` runner) report a TTY but return EOF from stdin, which made `input()` raise `EOFError` and abort setup. The path prompts now catch it and fall back to the shown default.

## [0.5.8] - 2026-09-21

### Added

- **Submission provenance export** — every successful `queue_prompt` now also returns `effective_seeds`, a `{node_id: {seed_field: value}}` map of the seed values actually written into the graph, and `submitted_workflow_sha256`, a digest of the graph that was actually POSTed. Both backends report the same two fields. `effective_seeds` is read back off the prepared graph rather than re-derived from the template, so it reflects seed randomization *and* the caller-injected seeds that randomization preserves — a template exposing a `seed` input reports the value the user passed, everything else reports the value that was rolled. Booleans are excluded so the map agrees exactly with the same map extracted back out of a saved PNG. Canonicalization for the digest is sorted keys, no whitespace, no NaN/Infinity, making it stable under key reordering and directly comparable to a digest taken from the graph embedded in the output image; a graph that will not serialize logs a warning and omits the field rather than failing the submission. The graph itself is deliberately not returned — ComfyUI already embeds it in the saved PNG, and carrying ~10 KB in every response would bloat the common case.
- **Krea 2 Turbo starter templates** — `image_krea2_turbo_t2i` and `image_krea2_turbo_style_reference`, both `backend: "local"`, converted from Comfy-Org's `image_krea2_turbo_t2i` and `image_krea2_turbo_int8_image_style_reference` templates. Both upstream workflows wrap the entire pipeline in a *Text to Image (Krea-2 Turbo)* subgraph, so the export was flattened to ComfyUI's `<parent>:<inner>` API ids (`30:3`, `30:15`, …) and the inner nodes exposed directly — injecting into the subgraph wrapper would otherwise hit nothing. The text-to-image template is the 8-step distilled DiT (cfg 1.0, euler/simple) on `krea2_turbo_fp8_scaled` with the Qwen3-VL 4B encoder and Qwen-Image VAE; the style-reference template swaps in the INT8 checkpoint and ostris's `krea2_style_reference` LoRA, encoding one reference image through `TextEncodeQwenImageEditPlus` → `FluxKontextMultiReferenceLatentMethod` → `CFGGuider`/`SamplerCustomAdvanced`, and shares the encoder and VAE with the first, so running both costs one extra checkpoint and one extra LoRA. Both size output through a `ResolutionSelector` — 8 `aspect_ratio` labels (1:1 through 21:9) drive its combo, and a `resolution` enum its megapixel budget, capped at `1k`/`1.5k`/`2k` because Krea 2 is only trained for 1K–2K. Both accept an optional `seed` and `lora_strength`; steps stay pinned at 8. The upstream LLM prompt-enhancement pass (`TextGenerate` behind a `prompt_enhance` toggle, on by default) is removed rather than toggled off: Claude writes the prompt, and a second model rewriting it before generation is not wanted. `model_requirements` declares every download with exact `size_bytes`, including all nine official style LoRAs (~470 MB each). Total shipped starters now twenty-one.
- **Enum template inputs** — an input declaring `"input_type": "enum"` maps one named choice onto a `value` for its own node/field, a list of extra `{node_id, field, value}` `patches`, and optional `prompt_prefix` / `prompt_suffix` text joined onto another input's prompt string. This is what makes the Krea-2 `style` input work: the editor's `CustomCombo` node auto-fills a LoRA's trigger word in the UI, but that plumbing doesn't run over the API, so the sidecar carries the name → filename + trigger mapping and slop-studio writes the trigger into the prompt itself. A patch `value` of `[node_id, slot]` is a link reference, so choosing a style also rewires the sampler's `model` input onto the LoRA loader — the shipped default leaves that loader unreachable, so ComfyUI never validates its `lora_name` combo and `style: "none"` runs without any LoRA file on disk. `add_template` / `update_template` validate the option shape, that `default` names a real option, and that `prompt_input` names a real sibling input; an unknown option at submission time is a terminal `invalid_inputs` error listing the supported set. Applies on both backends.
- **TRELLIS.2 and Pixal3D image-to-3D starter templates** — `image_to_3d_trellis2` and `image_to_3d_pixal3d`, both `backend: "local"`, turning a single reference image into a textured `.glb` mesh with PBR maps (base colour, metallic, roughness, ambient occlusion, normal). No text prompt: geometry and texture come entirely from the image. Converted from ComfyUI's official `3d_pixal3d_trellis2_image_to_model` template and split at the workflow's model switch, so each ships only the nodes and downloads its branch needs — TRELLIS.2 skips MoGe entirely. Shared spine: BiRefNet background removal → `ImageCropToMask` square composite → DINOv3 conditioning → structure/shape/cascade-upsample/texture sampling on the Trellis2 stages → remesh → decimate → UV unwrap → texture + AO + normal bake. The branches differ in conditioning: `Trellis2Conditioning` uses global DINOv3 tokens at `pad_factor` 1.0, while `Pixal3DConditioning` back-projects high-resolution features using a per-image field of view estimated by MoGe-2, at `pad_factor` 1.1 (the values each node's own tooltip asks for; the official template compromises on a single shared 1.1). Optional `shape_resolution` (1024–2048, default 1536), `texture_resolution` (default 4096) and `face_count` (default 700000) inputs; `model_requirements` declares every download with exact `size_bytes` (~9 GB for TRELLIS.2, ~10 GB for Pixal3D) so `check_requirements` / `download_models` work before the first run. Both terminate in `SaveGLB` rather than the official template's `Save3DAdvanced`, whose UI payload is a bare path list that output retrieval cannot consume. Total shipped starters now nineteen.

### Changed

- **Output retrieval is no longer image-only** — `get_image` scanned each completed job's ComfyUI history for an `images` key and reported `completed_no_output` for anything else, so a 3D template's mesh was unreachable. Both orchestrators (local and cloud) now share `_first_output_file`, which scans a fixed key order — `images`, `3d`, `gifs`, `videos`, `audio` — and returns the first saved file, accepting both `{filename, subfolder}` dicts and the bare filename strings the cloud backend can return. `images` is scanned first so every existing image template resolves exactly as before. Thumbnail generation is now gated on the output's suffix: a `.glb` is never handed to PIL, and `thumbnail_base64` is simply absent for non-image output rather than being logged as a failed conversion.
- **`open_gallery` accepts 3D meshes** — the extension allowlist adds `.glb`, `.gltf`, `.obj`, `.stl`, `.ply`, `.fbx`, `.usdz` alongside the image formats (output-directory confinement is unchanged). A single mesh opens in the OS 3D viewer; in a multi-file HTML gallery, meshes render as a labelled card that opens the file when clicked, since drawing one inline would mean pulling a WebGL viewer off a CDN and failing silently offline.
- **`output_keys` template metadata is now documented as descriptive** — it names the output collection key a template's terminal node writes and is asserted by the starter-template canaries (a template declaring `["3d"]` must carry exactly one `SaveGLB` and no image-saving node that would shadow the mesh), rather than being reserved-but-unused.

## [0.5.7] - 2026-06-10

### Security

- **`post_to_bluesky` image path confinement + content verification** — post images must now resolve inside `OUTPUT_DIR` (same allowlist confinement `open_gallery` already had), carry an image extension (`.png .jpg .jpeg .webp .gif .bmp .tiff`), and parse as a real image via PIL (`Image.verify`, offloaded through `asyncio.to_thread` so the async path never blocks). Posting publishes the file's bytes to a public network, so a prompt-injected path like `~/.ssh/id_rsa` must not be uploadable. Rejections return the canonical error codes: `invalid_path` (outside output dir), `validation_failed` (wrong extension / not a parseable image), `permission_denied` (unreadable), `file_not_found`.
- **`route_for_prompt_id` native-id charset validation** — prompt ids are interpolated into backend URL paths (`/history/{id}`, `/api/job/{id}/status`), so characters like `/ ? # %` or whitespace could redirect the GET to a different endpoint. The router now rejects any native id not matching `[A-Za-z0-9_:-]+` at the single choke point before backend dispatch, covering `check_next_job` and `get_image` on both backends.
- **Repository URL corrected to `github.com/Sathias23/slop-studio`** in `manifest.json`, the scaffolded CLAUDE.md template, and the CHANGELOG compare links — the previously referenced `sathias` username is unregistered and squattable.

### Fixed

- **Windows test runs** — `tests/test_bluesky.py` failed to collect on Windows because the new root-skip guard called `os.geteuid()` (POSIX-only) at collection time; the guard now short-circuits on `os.name != "posix"`. The starter-template integrity tests now read the shipped template JSONs with explicit `encoding="utf-8"` instead of the platform default (cp1252 on Windows).

## [0.5.6] - 2026-06-05

### Added

- **Ideogram 4.0 starter template** — `image_ideogram4_t2i` for Ideogram 4.0, the 9.3B open-weights text-to-image foundation model with day-zero ComfyUI support. Tagged `backend: "local"`. The defining feature: the `prompt` input is a **structured JSON document** (passed as the `CLIPTextEncode` `text` string), not plain text — Ideogram parses it as a render spec (`high_level_description`, a `style_description` block with up to 16 hex `color_palette` entries, and `compositional_deconstruction.background` + `elements[]` carrying per-element `bbox`, `desc`, and palettes). `bbox` is `[y_min, x_min, y_max, x_max]` on a 0–1000 grid (resolved against the working `[128,149,354,810]` example; the blog spec and in-workflow note agree, while the bundled Gemma builder's system prompt has the axes transposed). `type: "text"` elements render literal in-image copy. The meta's `prompt` description embeds the full schema so generated prompts stay compliant. Pipeline flattens the official subgraph into API format (`98:`-prefixed node ids): Qwen3-VL 8B encoder (`type: "ideogram4"`) + `flux2-vae`, asymmetric classifier-free guidance via `DualModelGuider` over a conditional (`ideogram4_fp8_scaled`) + unconditional (`ideogram4_unconditional_fp8_scaled`) UNET pair with a `CFGOverride`, on the new `Ideogram4Scheduler` (Default preset: 20 `res_multistep` steps, `mu=0.0`, `std=1.75`); `noise_seed` is auto-randomized per run. `model_requirements` declares all four downloads (vae, both diffusion checkpoints, text encoder) for `check_requirements` / `download_models`. 7 aspect ratios (1:1–9:16). NOTE: Ideogram 4.0's safety filter lives in the model weights — blocked/blank results are the model's own filter, not ComfyUI. Total shipped starters now seventeen.

### Changed

- **`post_to_bluesky` hashtag guidance** — clarified the tool docstring (and the generated CLAUDE.md template) that hashtags must be passed via the `tags` parameter, not written inline as `#tag` in the post `text`. The body is not scanned for hashtags, so inline `#tag` strings render as plain, non-facetted, non-searchable text.

## [0.5.5] - 2026-05-29

### Added

- **`report_issue` MCP tool** — returns the canonical GitHub issue URL plus a structured checklist (version, what-was-tried, what-happened with the `error_type`/`error` from the failing tool, OS, backend) to gather before filing a slop-studio bug. The version is read dynamically via `importlib.metadata.version("slop-studio")` so it can't drift from `pyproject.toml`; falls back to `"unknown"` with an explanatory `note` when package metadata can't be resolved (raw-source dev). The docstring scopes the tool to slop-studio's own behavior and explicitly routes generation-quality complaints (blur, aspect ratio, prompt adherence) upstream to ComfyUI / the model, keeping the bug channel clean.

## [0.5.4] - 2026-05-09

### Added

- **Template model requirements + auto-download** — templates can now declare the local model files they need in their `.meta.json` under `model_requirements: [{filename, subfolder, url, sha256?, size_bytes?, auth?}]`. Two new MCP tools resolve them: `check_requirements(template)` is read-only and reports which declared files are present vs missing under `<comfyui_dir>/models/<subfolder>/<filename>`; `download_models(template)` streams missing files atomically (`<target>.partial` → rename) with inline sha256 + `size_bytes` verification, https-only enforcement, manual https→https redirect handling that strips `Authorization` on cross-origin (so HuggingFace LFS → CDN flows don't leak the bearer), and `.partial` cleanup on every failure path. Auth tokens come from env (`HF_TOKEN`, `CIVITAI_API_KEY`) or `~/.config/slop-studio/credentials.json`, sanitized for control chars / non-ASCII before being placed in headers, never logged. Models directory is derived from the existing `comfyui_dir` config saved by `slop-studio init`, with `SLOP_STUDIO_COMFYUI_DIR` and `SLOP_STUDIO_COMFYUI_MODELS_DIR` env overrides for split layouts. The validator enforces https URLs, rejects path traversal, control characters, and `subfolder == "."` at write time. Existing starter templates still ship without `model_requirements` — populate per-template as the URLs/hashes are confirmed.

## [0.5.3] - 2026-05-06

### Added

- **Luma UNI-1 starter template** — `api_luma_uni_1_image_create` for Luma's UNI-1 image model (the reasoning-and-generation flagship from Luma's image lineup), wrapping ComfyUI's `LumaImageNode2` partner node. Tagged `backend: "cloud"` since the node proxies upstream through Comfy Cloud's partner-API infrastructure. Aspect-ratio set covers Luma's full nine explicit ratios (`1:1, 3:2, 2:3, 16:9, 9:16, 2:1, 1:2, 3:1, 1:3`); when no `aspect_ratio` is passed, the workflow's baked-in `auto` lets the model pick. `LumaImageNode2` is also added to `PARTNER_API_CLASS_LABELS` so partner-API auth forwarding (`extra_data.api_key_comfy_org`) fires at submission — without that registration the node would 403 at execution despite the prompt being accepted. Total shipped starters now sixteen.

## [0.5.2] - 2026-05-05

### Added

- **ERNIE-Image starter templates** — `image_ernie` and `image_ernie_turbo` for Baidu's ERNIE-Image (8B Diffusion Transformer, Apache-2.0). Standard runs 20 euler steps at cfg 4 (~60s); turbo is the DMD/RL-distilled 8-step variant at cfg 1 (~30s, ~2× faster). Both tagged `backend: "local"` and ship the bundled prompt-enhancer chain so terse user prompts get rewritten before encoding. Reuses the Flux.2 stack's `ministral-3-3b` CLIP and `flux2-vae`; new downloads needed are `ernie-image.safetensors` / `ernie-image-turbo.safetensors` and the shared `ernie-image-prompt-enhancer.safetensors`. Heavy: ~24 GB VRAM. Aspect-ratio set mirrors the `flux2_klein` family (1:1 through 43:18 ultrawide).

## [0.5.1] - 2026-04-22

### Fixed

- `post_to_bluesky` now emits AT Protocol **link facets** for URLs in the post text, not just for hashtags. Previously a post containing `github.com/Sathias23/slop-studio` rendered as plain, unclickable text in every Bluesky client — the official composer's auto-linkify only fires for posts authored in its own UI. The fix detects three URL shapes (scheme-prefixed `https://…` / `http://…`, `www.…`, and bare `domain.tld/path` across a conservative TLD allowlist), strips trailing sentence punctuation, and prepends `https://` to bare-domain matches so the facet uri is always well-formed. Version strings (`v0.5.0`) and filenames (`README.md`) are deliberately not linkified.

## [0.5.0] - 2026-04-22

### Added

- **OpenAI GPT Image 2 starter templates** — `api_openai_gpt_image_2_t2i` (text-to-image) and `api_openai_gpt_image_2_image_edit` (single-reference edit). Both tagged `backend: "local"` since Comfy Cloud doesn't yet ship gpt-image-2. Aspect ratio uses the shared 10-label vocabulary (`1:1, 3:2, 2:3, 4:3, 3:4, 5:4, 4:5, 16:9, 9:16, 21:9`) mapped to OpenAI's three documented sizes (1024x1024, 1536x1024, 1024x1536); the sidecar descriptions call out the collapse so users aren't surprised when e.g. `16:9` and `21:9` both resolve to `1536x1024`.
- **Starter-template cross-file integrity canary** (`tests/test_templates.py::test_starter_template_meta_matches_workflow`) — parametrized over every shipped starter pair, asserts that node_ids and fields referenced by each `.meta.json` actually exist in the paired workflow JSON. Catches drift that `_validate_metadata` can't see on its own.
- `scripts/smoke_gpt_image_2.py` — one-shot live harness that submits a low-quality GPT Image 2 job to local ComfyUI and polls to completion. Intended for manual verification after template changes.

### Fixed

- **Local-backend submissions of partner-API templates now forward `extra_data.api_key_comfy_org` on the `/prompt` payload**. Previously every `api_*` template (Flux 2 Pro, Nano Banana Pro, GPT Image 2) ran locally would 403 at execution with `Unauthorized: Please login first to use this node` because `cloud.py:201` attaches the key only on cloud submissions — partner nodes proxy through ComfyUI's account-API infrastructure even when executed locally. The fix scans the prepared workflow for known partner `class_type`s (`OpenAIGPTImage1`, `Flux2ProImageNode`, `GeminiImage2Node`), reuses the existing `comfy_cloud.api_key` credential (no new env var or credential slot), and fails fast with a clear `auth_failed` error *before* the image-upload step when the key is missing. Non-partner workflows keep their payload shape unchanged.
- `_randomize_seeds` capped at int32 max (`2**31 - 1`) instead of int64. The `OpenAIGPTImage1` node validates `seed` as int32 and rejects anything larger with `value_bigger_than_max` at submission. 2.1B unique values remains plenty of cache-collision headroom, and int32 values are valid int64 inputs so the cap is safe for every other node in the catalogue.

### Changed

- `slop-studio auth --comfy-cloud` prompt copy and argparse help now explain the key's dual role — it's required for Comfy Cloud submissions AND for any local workflow that uses a Comfy partner-API node (OpenAI GPT Image, Flux 2 Pro, Gemini/Nano Banana, etc.). Surfacing this at the auth prompt means users don't have to reverse-engineer why their first `api_*` template run failed.

## [0.4.5] - 2026-04-18

### Added

- All three Nano Banana Pro templates (`api_nano_banana_pro_text_to_image`, `api_nano_banana_pro_1img`, `api_nano_banana_pro_2img`) now expose the full ten-ratio Gemini 3 Pro Image set — `1:1, 3:2, 2:3, 4:3, 3:4, 5:4, 4:5, 16:9, 9:16, 21:9` — via the top-level `aspect_ratio` argument of `queue_prompt`. Previously aspect ratio was baked into the workflow JSON and required a manual template edit
- Template meta-schema gains a `field_map` alternative on `resolution_nodes` entries: `{"node_id", "field_map": {src_key: dest_field}}`. Used by API-node templates whose ratio input is a string field on the node (e.g. Gemini's `aspect_ratio: "3:4"`) rather than integer width/height. The legacy `width_field`/`height_field` pair keeps working unchanged; mixing both shapes on a single entry is rejected at `add_template`/`update_template` time

### Changed

- Consolidated the two template directories into one canonical location at `slop_studio/assets/starter-templates/`. The top-level `templates/` was deleted — it had drifted from the package-asset copy (stale descriptions, different placeholder filenames) and forced every template change into two places. `TEMPLATES_DIR` default now resolves to the package asset; the `.mcpb` packager no longer ships a separate top-level `templates/` directory (starter-templates already rides along inside the `slop_studio/` package copy). Consumer projects are unaffected — `slop-studio init` still scaffolds a project-local `templates/` from the package asset, and the per-project `SLOP_STUDIO_TEMPLATES_DIR` override still wins

## [0.4.4] - 2026-04-18

### Fixed

- Cloud-backend submissions now forward the ComfyUI account API key in `extra_data.api_key_comfy_org` on every `/api/prompt` call, so partner-API nodes (Flux2Pro, Nano Banana Pro, etc.) authenticate upstream. Previously every `api_*` template was accepted by the cloud (returning a valid `prompt_id`) but then failed at execution with `Unauthorized: Please login first to use this node`, because only the `X-API-Key` header was being sent and partner nodes look elsewhere for their auth. Reuses the existing `COMFY_CLOUD_API_KEY` — it's the same key at platform.comfy.org for both REST auth and partner-node billing. No config changes required

## [0.4.3] - 2026-04-18

### Added

- `api_nano_banana_pro_text_to_image` starter template — pure text-to-image variant of the Nano Banana Pro (Gemini 3 Pro Image) workflow with no reference image input. Uses the same `GeminiImage2Node` as the 1img / 2img variants but omits the `images` field (the API-node schema marks it optional). Tagged `backend: "cloud"`. Shipped as a starter so new projects scaffolded via `slop-studio init` pick it up alongside the other cloud templates

## [0.4.2] - 2026-04-18

### Fixed

- Cloud backend registration is now **lazy**: the MCP server picks up a newly-configured `COMFY_CLOUD_API_KEY` / `credentials.json` entry on the next tool call, without requiring a process restart. Previously, `slop_studio/backends/router.py` captured the key at module import time, so running `slop-studio auth --comfy-cloud` mid-session produced persistent `auth_failed` errors until the user fully quit and reopened Claude Code / Desktop. Key rotation also takes effect on the next call — the old `CloudBackend` instance is replaced in-place
- `check_next_job` and `get_image` on the cloud path now map 401/402/403/429 through the Story 6.7 error taxonomy (`auth_failed`, `no_credits`, `account_issue`, `rate_limited`) instead of blanket-wrapping every HTTP error as `transient_error("unreachable")`. Previously an auth failure mid-polling read like "cloud is down — retry" and Claude would usefully retry several times before giving up. The submit path has always mapped correctly; this brings the other two router-level cloud calls into line via a new public `CloudBackend.http_error_to_dict` helper. 5xx responses still correctly surface as transient `unreachable`
- `CloudBackend.history()` switched from `/api/history/{id}` to `/api/history_v2/{id}`. The v1 endpoint rejects `X-API-Key` auth with `401 "authentication method not allowed"` (it only accepts web session cookies), while v2 accepts the API key the rest of the backend already uses. The probe-spike §A.7 item 4 finding was collected from a session-cookie-authenticated context and didn't hold under API-key auth. Without this fix, every successful cloud submission produced a 401 on the follow-up `check_next_job` / `get_image` call even though the cloud had completed the job

## [0.4.1] - 2026-04-18

### Changed

- `slop-studio auth` now configures Bluesky and/or Comfy Cloud credentials with **merge-not-clobber** semantics — configuring one service never wipes the other. Interactive menu by default; `--bluesky`, `--comfy-cloud`, or `--all` flags bypass the menu. Existing non-empty blocks trigger a per-service overwrite confirmation that defaults to **No** (stray Enter keeps the existing entry). Writes are atomic (temp-file + `os.replace`) and reassert `0o600` on replacement. Malformed `credentials.json` — including valid JSON whose top-level or per-service value isn't an object — is surfaced as a terminal error with a manual-fix hint (the file is never auto-deleted). `EOF` on any prompt exits `1` with a clean error instead of a traceback

## [0.4.0] - 2026-04-18

### Added

- `open_comfy_cloud_portal` MCP tool opens `https://platform.comfy.org/` in the default browser — the realization of the pointer already referenced in Story 6.7's `no_credits` / `account_issue` / `auth_failed` error messages. Pure URL opener: no authentication, no API key, no cloud config required (Story 6.8)
- **Comfy Cloud backend support** (Epic 6): pluggable execution backend behind a per-template `backend` routing field, configured via `COMFY_CLOUD_API_KEY` env var or `credentials.json`. Adds the `open_comfy_cloud_portal` MCP tool, cloud-specific error codes (`auth_failed`, `no_credits`, `account_issue`, `rate_limited`), and three optional `.meta.json` fields (`backend`, `output_keys`, `cloud_estimate_credits`). See [docs/comfy-cloud-integration.md](docs/comfy-cloud-integration.md) for the architectural overview and design rationale (Story 6.9)
- Seven new cloud starter templates scaffolded into every new project by `slop-studio init`: three Flux.2 [pro] API variants (`api_flux2_pro_1img` / `_2img` / `_4img`), two Google Gemini 3 Pro Image (Nano Banana Pro) variants (`api_nano_banana_pro_1img` / `_2img`), a Flux.2 Dev FP8-mixed text-to-image workflow (`image_flux2_text_to_image`), and a promotion of `image_flux2` to a starter template. All tagged `"backend": "cloud"`. The canary test that used to require every starter be `backend=local` has been widened to require any explicit backend (`local` or `cloud`) — preventing starters from silently inheriting `SLOP_STUDIO_DEFAULT_BACKEND`

### Fixed

- Cloud starter-template input filenames namespaced to avoid collision across templates in a shared ComfyUI input dir (`api_flux2_pro_4img`); description of `api_flux2_pro_1img` corrected to reflect the single-slot `BatchImagesNode` routing (Greptile review)

## [0.3.6] - 2026-04-17

### Added

- Four new terminal error reason codes for Comfy Cloud failures: `auth_failed` (401), `no_credits` (402), `account_issue` (403), and `rate_limited` (429). The messages for `no_credits` / `account_issue` / router `auth_failed` name `open_comfy_cloud_portal` so Claude can call it directly once Story 6.8 ships the tool (Story 6.7)
- Optional `backend` kwarg on `terminal_error` / `transient_error` helpers. When set, the returned dict gains a `"backend"` key (`"local"` / `"cloud"`) giving Claude single-glance provenance when a tool fails mid-batch. Absent kwarg preserves the original four-key shape, so all existing callsites stay compatible (Story 6.7)
- 429 disambiguation via the response body `code` field — `payment`, `billing`, `account`, or `subscription` substrings surface as `account_issue` (user must top up / fix billing); everything else stays `rate_limited` (wait and retry) (Story 6.7)
- Defensive API-key scrubbing on cloud 403 body previews — any raw key echoed in the response body is replaced with its masked form before entering the user-visible error message (NFR-C3) (Story 6.7)

### Changed

- Cloud 429 is now terminal (`rate_limited` / `account_issue`) instead of the Story 6.4 placeholder `transient_error("unreachable")`. Per NFR-C5 there is no auto-retry or backend fallback at the tool-handler layer; Claude decides whether to re-submit (Story 6.7)
- Cloud 401 maps to `auth_failed` instead of the Story 6.4 placeholder `invalid_inputs`, with a masked key in the message and a link to the platform portal (Story 6.7)
- `safe_tool`'s `internal_error` and router caller-input errors (unknown backend, empty batch, mixed-backend batch, unknown prompt_id prefix) deliberately stay untagged. Their layer has no single-backend provenance, so a `"backend"` key would mislead. A canary test locks this scope boundary (Story 6.7)

### Fixed

- `_parse_error_body` now coerces `body["code"]` to `str` so numeric codes don't crash `_is_account_issue_code`'s `.lower()` call (Story 6.7 code review)
- Cloud error previews on the 400 and 422 paths are now sliced to `[:200]`, matching the 402/403/429 handling — stops a multi-kilobyte cloud response from inflating the error dict (Story 6.7 code review)
- Router `_prepare_and_submit` now tags errors with `backend=backend.name` instead of the hardcoded cloud helpers, so a future non-cloud backend routed through this function won't be mislabelled as `"cloud"` (Story 6.7 code review)
- `manifest.json` re-synced to match `pyproject.toml` after the Story 6.6 release missed it — unblocks the `build-mcpb` test suite (Story 6.7 code review)

## [0.3.5] - 2026-04-17

### Added

- Optional `.meta.json` fields: `backend` (`"local" | "cloud" | "either"`), `output_keys` (`list[str]`), and `cloud_estimate_credits` (non-negative number). `add_template` / `update_template` validate each on write; absent-by-default keeps existing templates working unchanged (Story 6.6)
- `list_templates` entries now include a `backend` field, defaulting to `"local"` when absent; `get_template` normalizes the same default in its response (Story 6.6)

### Changed

- `route_submission` consults the template's declared `backend` when no `backend_override` is passed: `"local"` / `"cloud"` lock the submission to that backend, `"either"` and absent/unreadable meta fall through to `DEFAULT_BACKEND_NAME`. `backend_override` still wins over the template's declaration (Story 6.6)
- Shipped starter templates (`flux2_klein`, `flux2_klein_ultrawide`, `flux2_klein_edit`) now declare `"backend": "local"` — `UnetLoaderGGUF` is rejected by Comfy Cloud, so explicit tagging prevents silent regressions for users running with `SLOP_STUDIO_DEFAULT_BACKEND=cloud` (Story 6.6)

## [0.3.4] - 2026-04-17

### Added

- `config.COMFY_CLOUD_URL`, `config.DEFAULT_BACKEND`, and `config.get_comfy_cloud_api_key()` — Comfy Cloud API key, base URL, and default backend now resolve through the same `env → credentials.json → config.toml → default` chain used by Bluesky credentials. `~/.config/slop-studio/credentials.json` accepts a `comfy_cloud.api_key` entry alongside the existing `bluesky` block (Story 6.5)
- `auth_failed` terminal error reason at the cloud-not-registered branch, with guidance naming both credential surfaces (env var + `credentials.json`). Story 6.7 will add the remaining new reason codes (Story 6.5)

### Changed

- `slop_studio.backends.router` reads cloud config via the new `slop_studio.config` getters instead of raw `os.environ` reads. `DEFAULT_BACKEND_NAME` is now sourced from `config.DEFAULT_BACKEND`, so `SLOP_STUDIO_DEFAULT_BACKEND=cloud` routes default submissions to cloud when a key is configured (Story 6.5)

## [0.3.3] - 2026-04-17

### Added

- `CloudBackend` (Comfy Cloud REST API) registered behind the `COMFY_CLOUD_API_KEY` env flag. `check_next_job` and `get_image` round-trip the `"cloud:<id>"` prefix; submissions still default to local (Story 6.4)
- `image_flux2` cloud template and `scripts/probe_cloud.py` probe-real script for validating the cloud API contract (Story 6.4)

## [0.3.2] - 2026-04-16

### Changed

- Returned `prompt_id` values from `queue_prompt` now carry a `"local:"` backend prefix (e.g. `"local:abc-123"`). `check_next_job` and `get_image` accept both the prefixed form and legacy bare ids — callers holding pre-0.3.2 ids continue to work (Story 6.3)
- Introduced a backend router (`slop_studio.backends.router`) between the MCP tool layer and `backends.local`, preparing the seam for a future cloud backend (Story 6.2)

### Fixed

- Normalised sanitisation of the `view()` image-URL handler and addressed deferred cleanup from the Stories 6.1/6.2 refactors (Story 6.2 followups)

## [0.3.1] - 2026-04-15

### Changed

- Extracted local ComfyUI backend from `slop_studio/comfyui.py` into `slop_studio/backends/local.py` behind a `Backend` interface (Story 6.1)

### Fixed

- Off-thread synchronous disk I/O and image decoding in the local backend (`_upload_image` verify, `get_image` write) so they no longer block the asyncio event loop

## [0.3.0] - 2026-04-08

### Removed

- `open_image` tool — replaced by `open_gallery` which now handles single images directly

### Changed

- `open_gallery` now accepts a single path or a list; single images open in the OS default viewer instead of generating an HTML gallery

### Added

- `open_gallery` tool for image viewing via OS viewer (single) or HTML gallery with lightbox (multiple)
- Claude Desktop integration: `desktop-config` CLI subcommand and setup docs
- MCPB Desktop Extension packaging
- Cross-platform process management abstraction
- Inline thumbnail previews in `get_image` responses
- Persistent config file and defensive tool handlers
- Interactive ComfyUI prompt during `init` with config persistence
- Idle timeout and automatic ComfyUI shutdown
- PID file tracking and orphan cleanup
- Lazy ComfyUI startup with health checks before use

### Fixed

- Ignore unresolved `${...}` placeholder env vars in config
- Add missing `resolution_steps` to `flux2_klein_edit` template
- Image extension allowlist for `open_gallery` tool
- Thumbnail size reduced to fit Claude Desktop tool result limit
- Auto-detect ComfyUI and populate `COMFYUI_START_CMD` in init

## [0.2.0] - 2026-04-06

### Added

- Auto-launch ComfyUI as a managed sidecar process
- Skip ComfyUI spawn when already running

### Fixed

- Kill entire process group on ComfyUI shutdown
- Use `/system_stats` for readiness polling instead of `/ready`

## [0.1.0] - 2026-04-05

### Added

- MCP server with ComfyUI workflow templates, job submission, monitoring, and image retrieval
- `slop-studio` CLI with `auth`, `init`, and `serve` subcommands
- `post_to_bluesky` tool for sharing images to Bluesky (supports up to 4 images per post)
- `check_next_job` tool for batch job polling
- `sloppify_prompt` tool for CLIP-based prompt synonymisation
- Image input support for Flux.2 Klein edit workflows
- Auto-load `.env` from project dir for credentials
- Workflow template validation
- Defensive hardening: config validation, injection guards, filename collision prevention
- CI build and test workflow
- MIT license

### Fixed

- Output and templates resolve to the art project dir, not the package dir

[Unreleased]: https://github.com/Sathias23/slop-studio/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/Sathias23/slop-studio/compare/v0.5.9...v0.6.0
[0.5.9]: https://github.com/Sathias23/slop-studio/compare/v0.5.8...v0.5.9
[0.5.8]: https://github.com/Sathias23/slop-studio/compare/v0.5.7...v0.5.8
[0.5.7]: https://github.com/Sathias23/slop-studio/compare/v0.5.6...v0.5.7
[0.5.6]: https://github.com/Sathias23/slop-studio/compare/v0.5.5...v0.5.6
[0.5.5]: https://github.com/Sathias23/slop-studio/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/Sathias23/slop-studio/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/Sathias23/slop-studio/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/Sathias23/slop-studio/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/Sathias23/slop-studio/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/Sathias23/slop-studio/compare/v0.4.5...v0.5.0
[0.4.5]: https://github.com/Sathias23/slop-studio/compare/v0.4.4...v0.4.5
[0.4.4]: https://github.com/Sathias23/slop-studio/compare/v0.4.3...v0.4.4
[0.4.3]: https://github.com/Sathias23/slop-studio/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/Sathias23/slop-studio/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/Sathias23/slop-studio/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/Sathias23/slop-studio/compare/v0.3.6...v0.4.0
[0.3.6]: https://github.com/Sathias23/slop-studio/compare/v0.3.5...v0.3.6
[0.3.5]: https://github.com/Sathias23/slop-studio/compare/v0.3.4...v0.3.5
[0.3.4]: https://github.com/Sathias23/slop-studio/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/Sathias23/slop-studio/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/Sathias23/slop-studio/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/Sathias23/slop-studio/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/Sathias23/slop-studio/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Sathias23/slop-studio/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Sathias23/slop-studio/releases/tag/v0.1.0
