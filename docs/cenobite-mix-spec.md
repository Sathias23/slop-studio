# Rendering with Flux3 Mix in Project Cenobite: a spec for Cenobite's team

## 1. What this is, and its evidence

Generated Horror ran blind rounds that compared two of this pack's techniques against a plain prompt. At round 3's tally the owner took a go with Flux3 Mix: "Go with Mix (Recommended)" (`_bmad-output/initiative-generated-horror/initiative-generated-horror.md`, Notes, the decision of 2026-11-28). Swap does not go. This spec tells Project Cenobite's team what to build so that the Curator can render with Mix on FLUX 3 Image Klein. It also says how thin the evidence is, and what the rounds did not test. Cenobite's team builds it. Nothing here edits Cenobite or slop-studio, and this story rendered no image.

It rests on these sources:

- **The pick lists.** `_bmad-output/initiative-generated-horror/rounds/round-1.json`, `round-2.json` and `round-3.json` are the counted rounds. `practice.json` is the tracer, which is not counted. Each list holds the owner's blind picks, the opened key that says which side each panel's technique was on, the strip picks and the tally.
- **The round files and their sets.** `data/horror/round-1.json` to `round-3.json` and `data/horror/practice.json` give each round's seeds, values and pre-declared `t`, and `data/horror/<round>/` holds each round's prompt sets.
- **The round workflows.** `workflows/horror-mix-strip.json` rendered every Mix strip, and `workflows/epic3-stock.json` rendered every baseline. Every pick list records ComfyUI commit `b894a864de9c0c73cc0ca848acd660fca890cebc`.
- **The tally, and the pack commit.** The spec's claims about the pack's code hold at pack commit `a54f37ee4073b673fdfe01285df76a1aa11e5ecc`, on `main`. `scripts/horror_round.py tally data/horror/round-3.json` was rerun at that commit, in a scratch repository that held every committed round file, set folder and pick list. It printed the lines quoted in §6, and the list it wrote equals the committed `round-3.json`, apart from `tallied_at`. The spec's first rerun ran on `tally` at `468d73fc4f5a1218dd5b8c87bfd74c431561e375`, which the pack's PR #165 changed before the spec's first version merged (PR #166, at `8141a7d3c1aea382e4a91d7f983fc8a35e837130`): `tally`'s running total now counts only the rounds at or before the named round. Round 3's output is unchanged by that change only because round 3 is the last round.
- **Project Cenobite at commit `926094c`,** read only: `templates/README.md`, `templates/image_flux3_klein_distilled_t2i.json` and its `.meta.json`, `agent/studio-limits.json` (its `templates` entries, each renderer's `templates` allowlist and `renderers.windows_cuda.endpoint` only), `README.md` ("Template and renderer selection") and `docs/renderer-transport.md` ("FLUX 3 Image Klein edit (local readiness)").
- **The pack's own files.** The initiative file's Notes (`_bmad-output/initiative-generated-horror/initiative-generated-horror.md`) and epic-rounds-and-go-no-go's `tickets/tickets.toml`; the code in `flux3_steer/mix.py`, `flux3_steer/strip.py`, `flux3_steer/encode_marked.py` and `nodes.py`; `docs/artist-guide.md`, `docs/phase0-findings.md` and `docs/order-free-alignment.md`; the `models` sections of `runs/E9-mix2/manifest.json` and `runs/E11-swap/manifest.json`; and `AGENTS.md`, this pack's instructions.

Every number below was recomputed from these files. A path under `templates/`, `agent/` or `integration/`, and the files `README.md` and `docs/renderer-transport.md`, are Cenobite's at `926094c`, except `templates/image_flux3_klein_distilled_mix2.json` and `templates/image_flux3_klein_distilled_mix2.meta.json`, the two new files this spec proposes (§2). Every other path is this pack's. In what follows, "the rounds" means the three counted rounds, and "Cenobite's Klein" means its `image_flux3_klein_distilled_t2i` template as it is at `926094c`.

## 2. The Mix template pair

Cenobite renders through template pairs: a workflow in API format and a `.meta.json` that slop-studio uses for input injection and routing (`templates/README.md`). The Mix pair below is named `image_flux3_klein_distilled_mix2`. Its graph is `workflows/horror-mix-strip.json` cut down to the path for one cell. It keeps that workflow's node ids, and it drops Flux3 Strip (`19`) and the strip's Save Image (`20`).

It holds only settings the rounds tested, with four exceptions:

- **The diffusion model's file name.** It takes Cenobite's, `flux3_image_klein_sd_int8_convrot.safetensors`. The rounds loaded `flux3-image-klein-int8-convrot.safetensors`, and the two files are byte for byte the same (initiative Notes, the Open question for epic 3, checked 2026-11-26).
- **The VAE's declared entry.** The meta's `model_requirements` entry for `flux2-vae.safetensors` is Cenobite's Klein meta's, with its sha256 and size. Those are not the installed file's, which the rounds loaded by that name (§8, check 3).
- **The seed.** The rounds ran seeds 101, 202 and 303 only. Any other seed is untested, and so is the fresh random seed that, by the meta's `inputs.seed` description, is used when none is sent.
- **`t` 0.25 and 0.75.** The meta offers them beside the default 0.5, but no blind panel ran them: only the owner's open strip picks support them (§5).

How the pair differs from Cenobite's Klein (`templates/image_flux3_klein_distilled_t2i.json`):

| | Cenobite's Klein | The Mix pair |
| --- | --- | --- |
| Text encoder | `qwen3vl_4b_int8_convrot.safetensors` (`18:2`) | `qwen3vl_4b_bf16.safetensors`, the one the rounds ran |
| Prompt upsampler | `TextGenerate` `18:11` with its own CLIPLoader `18:12` and system prompt `18:14`, chosen by `ComfySwitchNode` `18:16` (`switch` true) | none: both prompts are encoded verbatim |
| Positive | `CLIPTextEncode` `18:4` on the switch's output | two `Flux3EncodeMarked` (`4`, `10`) into `Flux3Mix` `13`, with `Flux3Values` `18` giving its two weights |
| Size | `ResolutionSelector` `19`: 8 ratios, 1, 2 or 4 MP | `EmptyFlux2LatentImage` `6` at 1024 × 1024, `1:1` only |
| Sampler | KSampler `18:7`: 16 steps, cfg 1, euler, simple, denoise 1 | the same, as KSampler `7` |
| VAE and negative | `flux2-vae.safetensors`, empty `CLIPTextEncode` | the same |

`t` reaches Mix through Flux3 Values, so one injected value sets both weights. Values reads `t` as text, and its `mix2` pairing gives Mix's `weight_1` = 1 − t and `weight_2` = t, computed as the rounds computed them (`flux3_steer/strip.py`, `pair_values`). This is the spec's choice: the Curator sends one value, and the pack computes (1 − t, t) as the rounds did, so the Curator cannot send a weight pair the rounds never ran.

`templates/image_flux3_klein_distilled_mix2.json` (new):

```json
{
  "1": {
    "inputs": {"unet_name": "flux3_image_klein_sd_int8_convrot.safetensors", "weight_dtype": "default"},
    "class_type": "UNETLoader",
    "_meta": {"title": "Load Diffusion Model"}
  },
  "2": {
    "inputs": {"clip_name": "qwen3vl_4b_bf16.safetensors", "type": "flux3", "device": "default"},
    "class_type": "CLIPLoader",
    "_meta": {"title": "Load CLIP (Qwen3-VL 4B bf16, the encoder the rounds ran)"}
  },
  "3": {
    "inputs": {"vae_name": "flux2-vae.safetensors"},
    "class_type": "VAELoader",
    "_meta": {"title": "Load VAE"}
  },
  "4": {
    "inputs": {"text": "a flash photograph of a grinning circus clown standing beside an old red barn at night, cracked white greasepaint, a red smile, a lantern in one hand, tall dry grass, harsh light, black sky", "clip": ["2", 0]},
    "class_type": "Flux3EncodeMarked",
    "_meta": {"title": "Prompt 1 (prompt_1, encoded verbatim)"}
  },
  "10": {
    "inputs": {"text": "a flash photograph of a grey-skinned alien standing beside an old red barn at night, huge black almond eyes, a thin slit mouth, a lantern in one hand, tall dry grass, harsh light, black sky", "clip": ["2", 0]},
    "class_type": "Flux3EncodeMarked",
    "_meta": {"title": "Prompt 2 (prompt_2, encoded verbatim)"}
  },
  "18": {
    "inputs": {"values": "0.5", "pairing": "mix2", "label": "t"},
    "class_type": "Flux3Values",
    "_meta": {"title": "Flux3 Values (t; mix2 gives weights 1 - t and t)"}
  },
  "13": {
    "inputs": {"weight_1": ["18", 0], "weight_2": ["18", 1], "mode": "positional", "weight_3": 0, "weight_4": 0, "conditioning_1": ["4", 0], "tokens_1": ["4", 1], "conditioning_2": ["10", 0], "tokens_2": ["10", 1]},
    "class_type": "Flux3Mix",
    "_meta": {"title": "Flux3 Mix (positional, weights from Flux3 Values)"}
  },
  "5": {
    "inputs": {"text": "", "clip": ["2", 0]},
    "class_type": "CLIPTextEncode",
    "_meta": {"title": "Negative (empty, unused at CFG 1)"}
  },
  "6": {
    "inputs": {"width": 1024, "height": 1024, "batch_size": 1},
    "class_type": "EmptyFlux2LatentImage",
    "_meta": {"title": "Empty Flux 2 Latent"}
  },
  "7": {
    "inputs": {"seed": 101, "steps": 16, "cfg": 1, "sampler_name": "euler", "scheduler": "simple", "denoise": 1, "model": ["1", 0], "positive": ["13", 0], "negative": ["5", 0], "latent_image": ["6", 0]},
    "class_type": "KSampler",
    "_meta": {"title": "KSampler"}
  },
  "8": {
    "inputs": {"samples": ["7", 0], "vae": ["3", 0]},
    "class_type": "VAEDecode",
    "_meta": {"title": "VAE Decode"}
  },
  "9": {
    "inputs": {"filename_prefix": "Flux3_Klein_Mix", "images": ["8", 0]},
    "class_type": "SaveImage",
    "_meta": {"title": "Save Image"}
  }
}
```

The two sample prompts are round 3's `clown-alien-barn` set (`data/horror/round-3/clown-alien-barn.json`) with its `[[ ]]` marks taken out. §4 explains why the marks can go. The pack's three workflow checks (`tests/workflow_checks.py`, `CHECKS`) pass on this graph, and apart from the prompt texts, the seed, the save prefix, Values' one value and the diffusion model's file name, its inputs are `workflows/horror-mix-strip.json`'s.

`templates/image_flux3_klein_distilled_mix2.meta.json` (new):

```json
{
  "name": "image_flux3_klein_distilled_mix2",
  "model": "flux-3-image-klein-int8-convrot",
  "description": "FLUX 3 Image Klein text-to-image, step-distilled checkpoint, with Flux3 Mix from the comfyui-flux3-steer pack: two captions of one scene, each encoded verbatim by Flux3 Encode Marked, mixed position by position at weights 1 - t and t, then sampled at 16 euler/simple steps, cfg 1, 1024x1024. The settings are the ones the Generated Horror blind rounds tested: the Qwen3-VL 4B bf16 text encoder and no prompt upsampler. Needs the comfyui-flux3-steer pack loaded in the renderer's ComfyUI.",
  "backend": "local",
  "output_keys": ["images"],
  "inputs": {
    "prompt_1": {
      "node_id": "4",
      "field": "text",
      "type": "required",
      "description": "The first caption of the scene, encoded verbatim. Aim for about 40 words or fewer, close in length to prompt_2, as the rounds' captions were. Both captions must also pad to one length, or the render fails; at 72 prompt tokens (roughly 50 words) or fewer each, they always do."
    },
    "prompt_2": {
      "node_id": "10",
      "field": "text",
      "type": "required",
      "description": "The second caption: prompt_1's scene with the same framing, setting, lighting and style words in the same order, and another subject phrase and the words that describe it. Aim for about 40 words or fewer. Both captions must pad to one length, or the render fails; at 72 prompt tokens (roughly 50 words) or fewer each, they always do."
    },
    "t": {
      "node_id": "18",
      "field": "values",
      "type": "optional",
      "input_type": "enum",
      "default": "0.5",
      "description": "How far the mix moves from prompt_1 toward prompt_2: weights 1 - t and t. '0.5' (default) is the value the blind rounds tested; '0.25' leans to prompt_1 and '0.75' to prompt_2.",
      "options": {
        "0.25": {"value": "0.25"},
        "0.5": {"value": "0.5"},
        "0.75": {"value": "0.75"}
      }
    },
    "seed": {
      "node_id": "7",
      "field": "seed",
      "type": "optional",
      "description": "Sampler seed, for reproducing an earlier generation. Omit it and a fresh random seed is used on every submission. The rounds tested seeds 101, 202 and 303 only."
    }
  },
  "aspect_ratios": {
    "1:1": {"width": 1024, "height": 1024}
  },
  "resolution_nodes": [
    {"node_id": "6", "width_field": "width", "height_field": "height"}
  ],
  "model_requirements": [
    {
      "filename": "flux3_image_klein_sd_int8_convrot.safetensors",
      "subfolder": "diffusion_models",
      "url": "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy/resolve/main/diffusion_models/flux3_image_klein_sd_int8_convrot.safetensors",
      "size_bytes": 5827874779,
      "auth": "huggingface"
    },
    {
      "filename": "qwen3vl_4b_bf16.safetensors",
      "subfolder": "text_encoders",
      "sha256": "f0b24fc5c8d7c0ea6ca909da14c20af5cac53f22506be942c6c956f838b9630f",
      "size_bytes": 8875719408
    },
    {
      "filename": "flux2-vae.safetensors",
      "subfolder": "vae",
      "url": "https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors",
      "sha256": "d64f3a68e1cc4f9f4e29b6e0da38a0204fe9a49f2d4053f0ec1fa1ca02f9c4b5",
      "size_bytes": 336213556
    }
  ]
}
```

Notes on the meta:

- **Format.** `name`, `model` and `description` are required, and `inputs`, `aspect_ratios` with width/height `resolution_nodes`, `backend` and `output_keys` take the forms in `templates/README.md`. The `t` enum takes the form of the Klein meta's `prompt_upsampling` and `resolution` enums. Cenobite's README requires a template to declare `backend: "local"` and support `1:1`, and to give every input `type` `required` or `optional` (`README.md`, "Template and renderer selection").
- **`t` is text.** Its option values are strings, because Values' `values` field is a STRING.
- **No `steps` input.** KSampler `7` keeps 16 steps fixed, the only count the rounds ran, so the Curator cannot send an untested one.
- **`seed`.** Its description takes the Klein meta's wording for an omitted seed (`templates/image_flux3_klein_distilled_t2i.meta.json`, `inputs.seed`), and adds the seeds the rounds tested.
- **The diffusion model's entry** is the Klein meta's, unchanged.
- **The bf16 encoder's entry** gives the size and sha256 of the installed file of that name, as the `models` section of `runs/E9-mix2/manifest.json` and `runs/E11-swap/manifest.json` records it, on the same ComfyUI commit as the rounds, which loaded the file of that name from the same install. The round records are not in git, so no committed file records the rounds' own model hashes. It has no `url` or `auth`. The pack's artist guide names Hugging Face's `black-forest-labs/flux-3-image-klein-comfy` as the source of its model file names (`docs/artist-guide.md`, §2.2), but this spec did not check the file's path in that repository. So the entry is incomplete, and the pair may not install as given: Cenobite's team adds the `url`, and any other field its own metadata check needs, before adding the template.
- **The VAE's entry** is the Klein meta's, unchanged. It is not the file the rounds loaded: see §8.
- **No `expected_duration`.** No render through Cenobite has been timed. The artist guide gives about 5–7 seconds per distilled image on the pack's test PC, once the models are loaded (§2.2).

## 3. Readiness, the pack and the shared ComfyUI

**The node classes.** The graph uses three of the pack's classes: `Flux3EncodeMarked` (twice), `Flux3Values` and `Flux3Mix`. The rest are core: `UNETLoader`, `CLIPLoader`, `VAELoader`, `CLIPTextEncode`, `EmptyFlux2LatentImage`, `KSampler`, `VAEDecode` and `SaveImage`.

**The readiness Cenobite would add.** At `926094c`, Cenobite's local readiness is per template, from the fixed table `LOCAL_EDIT_READINESS` in `integration/renderer_transport.py`. It lists the Klein edit and both local MiniMax templates, and "the Klein T2I keeps none" (`docs/renderer-transport.md`, "FLUX 3 Image Klein edit (local readiness)"). Readiness checks every graph node class first, so a class the running ComfyUI lacks is `node_unavailable`. It then checks the model filenames, each effective input and, for the templates that need it, CUDA evidence from `/system_stats`. A failure settles the run `failed` with `submission_attempts: 0`, before any upload or job.

The Mix template needs such an entry more than the Klein T2I does, because its three pack classes exist only where the pack is loaded. So the spec proposes one row for `image_flux3_klein_distilled_mix2` on `windows_cuda`, with a CUDA device required, as the MiniMax T2I row has. It covers the eleven node classes above, the three model files of §2 (the readiness doc and the Klein T2I meta list four model files, while this template needs three: it has no upsampler) and the `t` enum. Then a ComfyUI without the pack stops at `node_unavailable` before anything is queued. Without such a row, nothing checks the pack's classes before the job is submitted.

The team also checks that its link check accepts this graph's two links from `Flux3Values` into Mix's FLOAT inputs `weight_1` and `weight_2`. Those are widget inputs driven by a link, and Values marks its outputs as lists (`OUTPUT_IS_LIST`, `nodes.py`, the Flux3 Values slot). With one value, each list holds one item, so Mix and the sampler run once.

**How the pack reaches the shared ComfyUI.** Cenobite's `windows_cuda` renderer reaches ComfyUI at `http://localhost:8188` (`agent/studio-limits.json`, `renderers.windows_cuda.endpoint`). That is the owner's ComfyUI, the one this pack's instructions keep on port 8188, while the pack's agents run their own instance of the same install on port 8190 (`AGENTS.md`, Policy). A junction, `custom_nodes\comfyui-flux3-steer`, points at the pack's main checkout, and ComfyUI loads the pack from it only when ComfyUI starts (`AGENTS.md`, "Conventions that differ from defaults"). Three things follow from that:

- **The pack is whatever the main checkout held at ComfyUI's last start.** A pack story that runs new node code on the real model works on a feature branch in that checkout, and switches it back to `main` after opening its PR (`AGENTS.md`, Conventions). So a render through Cenobite runs that branch's code if ComfyUI was started while the checkout was on a feature branch.
- **The pack is tested at one ComfyUI.** It is pinned to ComfyUI 0.45.0 at commit `b894a86` (`AGENTS.md`, Policy), and every round rendered there. Cenobite's Klein needs "ComfyUI 0.41.0 or newer" (its meta's `description`). The Mix template needs the version the pack is pinned to.
- **The pack's GPU runs share the same install and GPU.** They run on a second instance on port 8190 and ask the owner to close the one on 8188 first (`AGENTS.md`, Policy). So while a pack batch runs, the ComfyUI that Cenobite renders through is closed, and a Cenobite render sent then fails. The team does not schedule Mix renders during a pack batch.

## 4. Catalog entry and the Curator's prompt guidance

To enable a template, Cenobite adds an entry under `templates` in `agent/studio-limits.json`, with `guidance` and `input_formats`, and adds its ID to each eligible renderer's `templates` allowlist (`README.md`, "Template and renderer selection"). The Klein T2I's entry has the same shape. The Mix template's renderer is `windows_cuda` only:

```json
"image_flux3_klein_distilled_mix2": {
  "guidance": "FLUX 3 Image Klein (distilled) with Flux3 Mix on the Windows CUDA renderer: one image that mixes two captions of one scene, such as a figure that is two horror subjects at once. Write prompt_1 and prompt_2 as two captions of the same scene: the same framing, setting, lighting and style words, in the same order, with only the subject phrase and the few words that describe that subject changed. Aim for about 40 words or fewer in each caption, and keep the two close in length, as the rounds' captions were. Both must also pad to one length, or the render fails; at 72 prompt tokens (roughly 50 words) or fewer each they always do. Both are encoded verbatim, with no prompt upsampling. Do not type '[[' or ']]'. t '0.5' (default) is the even mix the blind rounds tested; '0.25' leans to prompt_1 and '0.75' to prompt_2. Square 1:1 and 16 steps only. Optional seed (omit it for a fresh random seed; the rounds tested 101, 202 and 303). Not available on the Mac renderer.",
  "input_formats": {
    "prompt_1": "text",
    "prompt_2": "text",
    "t": "text"
  }
}
```

Then `"image_flux3_klein_distilled_mix2"` is added to `renderers.windows_cuda.templates` only. It stays out of `renderers.original_mac.templates`, which at `926094c` lists neither Klein template, so the guidance's "Not available on the Mac renderer" holds by that allowlist.

Why the guidance reads as it does:

- **Two captions of one scene.** Every Mix set in the rounds was written this way. In `data/horror/round-3/dummy-corpse-train.json`, for example, prompt 1 is "a photograph of a [[ventriloquist dummy]] sitting alone in an old train compartment at night, a cracked painted face, a striped suit, a dim brass lamp, rain on the window", and prompt 2 has "[[mummified corpse]]" and "dried grey skin, rotten bandages" in their places. Positional Mix mixes the two encodings word position by word position (`flux3_steer/mix.py`, docstring), so words shared at the same places mix with themselves and the scene holds. The baseline each Mix cell beat was one plain prompt that names both subjects in words (each round file's `baseline`, such as round 3's "a photograph of a ventriloquist dummy that is a mummified corpse, ...").
- **Short, and close in length.** Positional Mix needs both prompts at prompt 1's length `L`. Otherwise it stops before sampling with `prompt 2: conditioning_2 has L = … but conditioning_1 has L = … (entry 0): a positional mix needs prompts of equal length` and a `Fix:` (`flux3_steer/mix.py`, `mix_conditioning`). The encoder pads every prompt up to a multiple of 80 tokens (`docs/phase0-findings.md`, §1 claim 2), so any two prompts of up to 72 tokens, roughly 50 words, share one length (`docs/artist-guide.md`, §3.5, "'Same length' means the padded length"). The rounds' 24 Mix prompts ran 21 to 35 words and 28 to 43 prompt tokens, and every one padded to `L` 80 (`scripts/check_pairs.py --mixes` over `data/horror/round-1` to `round-3`). So the guidance aims at about 40 words, inside what the rounds ran. 72 prompt tokens is not itself a hard limit: the hard rule is that both prompts pad to one `L`, and 72 prompt tokens each, which with the encoder template's 8 tokens make 80 (`docs/phase0-findings.md`, Q2), is the bound under which two prompts are sure to share `L` 80. Two prompts of 75 tokens each both pad to `L` 160 and mix, while one of 70 tokens and one of 75 pad to `L` 80 and `L` 160, and Mix refuses them. No round rendered a pair at `L` 160, though: every round prompt padded to `L` 80, so a longer pair is untested.
- **No `[[ ]]`.** The rounds' prompts marked the subject phrase, but Mix's output does not depend on the marks. Encode Marked strips them and encodes the clean text as `CLIPTextEncode` does (`flux3_steer/encode_marked.py`, docstring). Mix reads only the token map's `prompt` mask, and only in `order_free` mode, never the marked mask (`flux3_steer/mix.py`). So a marked and an unmarked prompt give the same image. A malformed mark, though, stops the render: Encode Marked refuses a nested `[[`, a `]]` with no `[[`, a `[[` never closed and an empty mark (`parse_marked_text`), and a balanced mark whose edge would cut through letters or digits or that covers no token (`flux3_steer/encode_marked.py`, the "it would cut through letters or digits" and "covers no token" refusals). Leaving marks out takes that risk away. Encode Marked also refuses a prompt over 1016 prompt tokens, and text that holds `embedding:`, a leading `<|im_start|>` or a literal `<|endoftext|>`.
- **Encode Marked, not `CLIPTextEncode`.** Mix checks each prompt against the token map Encode Marked binds to it, and it refuses a stock `CLIPTextEncode` conditioning (`AGENTS.md`, Conventions, the FLUX3_TOKENS binding). So the Encode Marked nodes stay in the graph even with no marks.

## 5. `t` values

Every round, the practice round included, pre-declared Mix's `t` as 0.5 on the values `0, 0.25, 0.5, 0.75, 1` (each `data/horror/<round>.json`, `mix.t` and `mix.values`). So every blind Mix panel compared the cell at `t` 0.5 with its baseline, and the go rests on `t` 0.5 alone.

The labelled strips were shown to the owner after each round's key was opened, so they were not blind. Each strip's popup asked which cells the next round should build on ("which cells should round 2 build on?", and in round 3 "round 4 or the finals"), with `t` 0 and `t` 1 pickable only through Other (`strip_picks.popup` in each pick list). So these picks chose cells to build on; they did not rate images. The owner's Mix strip picks over the three rounds were:

| `t` | 0 | 0.25 | 0.5 | 0.75 | 1 |
| --- | --- | --- | --- | --- | --- |
| Picks | 0 | 14 | 29 | 19 | 0 |

That is 62 picks over 36 Mix strips. Two strips, both in round 1, got "none". Neither end is a mix: `t` 0 gives prompt 1 alone, and `t` 1 gives prompt 2's tensor with prompt 1's dicts, since Mix with one active prompt copies that prompt's tensor and prompt 1 always sets the output's dicts, pooled output and binding (`flux3_steer/mix.py`, docstring).

So the template offers `0.5` as the default, with `0.25` and `0.75` as options that only the owner's open strip picks support. A team that wants only blind-tested values offers `0.5` alone.

## 6. What the go rests on

The rounds asked the owner one question per panel, "Which is the more striking or unexpected horror plate?", over two images labelled A and B. One was the technique's cell, the other the baseline, and a coin put them on the sides (`scripts/horror_round.py`, `panels`). Each technique had 12 panels a round: four sets at seeds 101, 202 and 303. A panel is a win when the owner picked the cell's side, a loss when the owner picked the baseline's, and decided when it is either. The go rule was fixed in two steps (initiative Notes, both decisions). On 2026-11-26, before round 1, the owner chose "Blind 2-up, 70% of 20 (Recommended)": a go needs at least 14 wins of 20 or more decided panels. On 2026-11-27, after round 1's counts were shown and before round 2 rendered, the owner chose to read it as 70% of decided, "70% of decided (Recommended)", checked at "Each tally from 20 on (Recommended)": a technique passes once it has 20 or more decided panels and 10 × wins ≥ 7 × decided. That option's words read: "At 70% of decided, chance alone gives either technique a go about 6.4% (cap round 3) or 6.9% (cap round 4)." Mix passes either reading (19 ≥ 14; 10 × 19 ≥ 7 × 25), and Swap fails both (13 < 14; 130 < 147).

Round 3's tally, rerun for this spec, ends with these three lines (wins-losses-both-neither):

```
running_total rounds=3 mix=19-6-6-5 swap=13-8-7-8 left_out=practice (practice)
go_rule mix decided=25 wins=19 passes=yes: 20 or more decided and 10 x 19 >= 7 x 25
go_rule swap decided=21 wins=13 passes=no: 10 x 13 < 7 x 21
```

Round 3 alone was `mix=8-1-2-1 swap=6-2-4-0`. Over the three rounds, Mix had 36 panels: 19 wins, 6 losses, 6 both and 5 neither, so 25 decided. Six things about that go:

- **The margin is two win-to-loss flips.** At 25 decided, the rule needs 18 wins (10 × 18 = 180 ≥ 175). Mix had 19. One win turned to a loss still passes (18 of 25); two fail (17 of 25, 170 < 175). A win turned to "both" or "neither" lowers decided as well as wins, so the margin is counted in win-to-loss flips.
- **The rate rests on rounds 2 and 3.** Each pick list's `tally.this_round` gives Mix: round 1 4 wins and 5 losses (4 of 9 decided), round 2 7 of 7, round 3 8 of 9. And each later round's sets were built from the owner's open strip picks of the round before (initiative R1), so the panels are not independent draws of the prompts the Curator will write.
- **The win rates by the cell's side.** From the opened keys: with Mix's cell on A, 9 wins of 11 decided; with it on B, 10 of 14. Swap's were 4 of 9 on A and 9 of 12 on B.
- **Round 3's coin was uneven.** It put Mix's cell on B in 10 of its 12 panels, against 5 of 12 in each of rounds 1 and 2. Counting both techniques, round 3's single-side picks were B 12 times of 17, and over the three rounds the owner picked A 20 times and B 26 times. Mix's own single-side picks were B 7 times of 9 in round 3, and A 13 times and B 12 times over the three rounds, and 7 of Mix's 8 round-3 wins were B picks. Mix's A-side rate (9 of 11) says its wins do not come from a lean toward B alone, but every one of these counts is small.
- **Swap does not go.** It won 13 of 21 decided (10 × 13 = 130 < 147). It was not failed at a cap: the go with Mix ended the rounds while Swap was short of the rule, and round 4 was dropped (initiative Notes, 2026-11-28).
- **The baseline was not Cenobite's Klein.** Every cell and every baseline rendered with the `qwen3vl_4b_bf16` encoder and no prompt upsampler (`workflows/horror-mix-strip.json`, `workflows/epic3-stock.json`). Cenobite's Klein runs `qwen3vl_4b_int8_convrot` with the Qwen3.5 9B upsampler on by default (`templates/image_flux3_klein_distilled_t2i.json`, nodes `18:2`, `18:11`, `18:16`; its meta's `prompt_upsampling` default `on`). So the go shows that Mix beat a plain prompt on the rounds' settings. It does not show that Mix beats Cenobite's Klein as it runs.

## 7. Does Mix carry to Cenobite's Klein as it runs?

No new render was made for this question (initiative Notes, 2026-11-28: "No run; state the gaps (Recommended)"). This answer reads Cenobite's Klein graph and the pack's code.

**With the upsampler on, Mix as tested does not carry.** In Cenobite's Klein, `TextGenerate` `18:11` rewrites the prompt before `CLIPTextEncode` `18:4` reads it. Its system prompt (`18:14`) asks for "ONE detailed, self-contained caption", says "A long request keeps its content but not its wording", and gives "Typical length is 100 to 350 words, more for complex scenes". A Mix template with upsampling would rewrite each of its two prompts on its own. That breaks Mix in three places:

- **The marks.** The system prompt asks for "no ... Markdown, headings, JSON, coordinates, ids or angle-bracket tokens", so the rewritten text may keep `[[ ]]` or drop them. Either way the image is the same, since Mix ignores the marks (§4). But a lone `[[` or `]]` in the rewritten text makes Encode Marked refuse it, and the render stops. So does a balanced mark that cuts through letters or digits or covers no token (§4).
- **The length.** Each word is at least one token, so a caption of 100 words or more is past the 72 prompt tokens that fit in `L` 80, and pads to `L` 160 or more. Two captions written apart land in the same multiple of 80 only when their token counts happen to fall in the same 80-token band. When they do not, positional Mix stops before sampling with its length error (§4).
- **The alignment.** When the lengths do match, positional Mix still mixes word position with word position. The rounds' prompt pairs shared their scene words, mostly at the same positions (§4). Two captions the upsampler wrote apart need not share their words, order or structure. Mixing long, unaligned captions position by position is untested. `order_free` mode takes prompts of any length, but the rounds never ran it, and it drops prompt-2 words that have no counterpart in prompt 1 (`docs/order-free-alignment.md`, §8).

So the template encodes the Curator's text verbatim, with no upsampler, and the Curator writes full captions to §4's guidance.

**With the upsampler off and the bf16 encoder, the template is the rounds' graph.** Its inputs are `workflows/horror-mix-strip.json`'s single-cell path, and the diffusion model file is byte-identical. Values with one value should give the weights the five-value strip gave at that value, since `pair_values` computes each value on its own. So a render at a round's set, seed and `t` 0.5 is expected to reproduce that round's cell, but no render has checked it (§8, check 4).

**On the int8 encoder, Mix is untested.** No pack node has run on `qwen3vl_4b_int8_convrot`. The pack's artist guide calls that encoder "untested with these nodes" (`docs/artist-guide.md`, §2.2). The template therefore names the bf16 encoder. Taking the int8 encoder instead is an option the team would have to test.

**Cenobite's other sizes and step counts are untested.** Cenobite's Klein meta exposes `resolution` `1mp`, `2mp` or `4mp`, eight aspect ratios and `steps`. The rounds ran 1024 × 1024 at 16 steps only, so the template offers `1:1` alone and has no `steps` input: KSampler `7` keeps 16 fixed.

**The diffusion model's other name changes nothing.** Cenobite's `flux3_image_klein_sd_int8_convrot.safetensors` and the rounds' `flux3-image-klein-int8-convrot.safetensors` are byte-identical (initiative Notes, checked 2026-11-26). Both are 5,827,874,779 bytes: Cenobite's meta's `size_bytes`, and the `models` section of the two run manifests of §2.

## 8. What Cenobite's team checks first

1. **The pack is loaded.** The ComfyUI at `http://localhost:8188` lists `Flux3EncodeMarked`, `Flux3Values` and `Flux3Mix` in its `/object_info`. The pack's main checkout was on `main` when that ComfyUI last started (§3). ComfyUI keeps no record of that from the pack, which logs nothing about its branch or commit when it loads (`__init__.py`, `nodes.py`). The nearest read, in PowerShell on the PC, takes the start time of the process that listens on port 8188, then asks the checkout's reflogs, through the junction, where `HEAD` and `main` pointed at that time, and whether that commit is §1's pack commit or a later one. It reads the process table and git only, and sends ComfyUI nothing. Set `$ComfyUI` to the install folder of the ComfyUI on port 8188 first:

   ```powershell
   $ComfyUI = '<the ComfyUI install folder>'
   $pack = "$ComfyUI\custom_nodes\comfyui-flux3-steer"
   $c = Get-NetTCPConnection -LocalPort 8188 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
   if (-not $c) { 'nothing listens on 8188: start ComfyUI, then run check 1 again' } else {
     $start = (Get-Process -Id $c.OwningProcess).StartTime.ToString('yyyy-MM-dd HH:mm:ss', [Globalization.CultureInfo]::InvariantCulture)
     $h = git -C $pack rev-parse "HEAD@{$start}" "main@{$start}"
     $h
     git -C $pack merge-base --is-ancestor a54f37ee4073b673fdfe01285df76a1aa11e5ecc $h[0]; "is-ancestor exit $LASTEXITCODE"
   }
   ```

   It passes when the two hashes are equal and the last line reads `is-ancestor exit 0`: the checkout's `HEAD` was at `main`'s commit when ComfyUI started, and that commit is §1's pack commit or a later one. Two different hashes mean ComfyUI loaded another commit, and `is-ancestor exit 1` means it loaded an older `main`. Either way the owner brings the checkout to the current `main` and restarts ComfyUI before the team relies on it. If nothing listens on port 8188, ComfyUI is not running, and the read gives no result until it is. If git warns that a log only goes back to a time after `$start`, the read does not pass either. The read cannot see uncommitted edits the checkout held at that time.
2. **The bf16 encoder is there.** The shared install's models folder holds `text_encoders/qwen3vl_4b_bf16.safetensors` with sha256 `f0b24fc5c8d7c0ea6ca909da14c20af5cac53f22506be942c6c956f838b9630f` (8,875,719,408 bytes). It is about 4 GB larger than the 4,858,559,240-byte int8 encoder Cenobite's Klein loads (its meta's `size_bytes`), so memory fit on Cenobite's GPU is a check of its own.
3. **Which VAE the renderer loads.** The installed `flux2-vae.safetensors`, which the rounds loaded by that name, has sha256 `868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3` and 336,211,292 bytes (the two run manifests of §2). Cenobite's Klein meta declares sha256 `d64f3a68e1cc4f9f4e29b6e0da38a0204fe9a49f2d4053f0ec1fa1ca02f9c4b5` and 336,213,556 bytes for the same name. Both templates load the file of that name from the same models folder, so they load the same VAE, whichever file it is. The team checks which file its models folder holds, and whether its own model check compares the declared hash. If it is not the rounds' file, the template's images are another, untested, setup. The team also makes sure no model download or check replaces the installed `flux2-vae.safetensors`, which the pack's recorded runs load too.
4. **A round cell reproduces.** Render the template on a round-3 Mix set at a round seed and `t` 0.5, with both prompts that set's, marks included or not. Compare its decoded-pixel sha256 with the matching cell's `pixel_sha256` in that round's `record.json`. The hash is the one `scripts/run_workflow.py` computes (`pixel_sha256`, through `decoded_sha256`): the sha256 of `"{width}x{height}x{channels}\n"` followed by the decoded pixels, so PNG metadata and compression do not count (`docs/decisions/adr-bit-identical-means-equal-decoded-pixel-hash.md`). Git does not track `record.json`: it lives only in the pack's main checkout, under `runs/horror/round-3/`. Cenobite's renderer runs on the same PC, so the team reads it there, read only, through the junction, as `$ComfyUI\custom_nodes\comfyui-flux3-steer\runs\horror\round-3\record.json`, with check 1's `$ComfyUI`. Each of its `images` entries with `role` `cell` gives the cell's `technique`, `subject`, `seed`, `t` and `pixel_sha256`. The team hashes the PNG exactly as ComfyUI's Save Image wrote it, not a converted or re-encoded copy, with the pack's own function, run from the pack's checkout:

   ```powershell
   Set-Location "$ComfyUI\custom_nodes\comfyui-flux3-steer"
   $png = '<the PNG that ComfyUI saved>'
   uv run python -c "import sys; from scripts.run_workflow import pixel_sha256; print(pixel_sha256(open(sys.argv[1], 'rb').read()))" $png
   ```

   An equal hash shows the template runs the rounds' setup. A different one points at the VAE, the pack's checkout, the ComfyUI version or the graph.
5. **The failure paths.** Send a pair whose prompts pad to different lengths, and a prompt with a lone `]]`. Each should come back as a failed render that carries the pack's message and its `Fix:`, with no image.
6. **Readiness.** With the row of §3 added, a ComfyUI without the pack gives `node_unavailable` and `submission_attempts: 0`.
7. **No Mix renders during a pack batch.** The ComfyUI on port 8188 is closed while one runs, so a render sent then fails (§3).
8. **An off-enum `t` is refused.** Send `t` as `2`, and as `0.25, 0.75`. Each must be refused before a job is submitted: readiness checks each effective input, and its refusal settles the run `failed` with `submission_attempts: 0` (§3). Flux3 Values itself would take both: `2` gives weights −1 and 2, inside its −10 to 10, and `0.25, 0.75` gives two weight pairs and two images (`flux3_steer/strip.py`, `pair_values`). So §2's "the Curator cannot send a weight pair the rounds never ran" holds only while Cenobite enforces the meta's `t` enum.

## 9. Not tested

None of these has been rendered or judged blind:

- **Mix on the int8 encoder**, `qwen3vl_4b_int8_convrot.safetensors`.
- **Mix with the prompt upsampler on**, or any upsampled text through Encode Marked.
- **`order_free` mode** in the rounds.
- **Mix at `t` 0.25 or 0.75 in a blind panel.** Only the owner's open strip picks support them.
- **Sizes other than 1024 × 1024, and steps other than 16**, including Cenobite's `2mp` and `4mp`, and its seven non-square ratios. The template exposes neither.
- **Seeds other than 101, 202 and 303.**
- **The VAE file Cenobite's Klein meta declares** (§8, check 3).
- **The template itself.** It is the round workflow's single-cell path, and the pack's workflow checks pass on it, but it has not been rendered as a Cenobite template, timed or fitted to Cenobite's GPU.
- **Prompts the Curator writes.** Every round prompt was drafted for the rounds, two captions of one scene, and approved by the owner by popup before its round rendered (initiative Notes for round 1; `_bmad-output/initiative-generated-horror/tickets/epic-rounds-and-go-no-go/tickets/tickets.toml` for rounds 2 and 3). Each later round's sets were also built from the owner's open strip picks of the round before (initiative R1), so the panels are not independent draws of the prompts the Curator will write. Whether the Curator's own pairs hold to §4's guidance, and how they fare, is untested.
- **Mix against Cenobite's Klein as it runs.** The go is over a plain prompt on the bf16 encoder with no upsampler (§6), not over Cenobite's default.
- **Anything beyond Mix on the distilled Klein.** That includes Swap, which does not go, and the base model, which only the finals rendered and which nothing counts.
