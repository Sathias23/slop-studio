import importlib
import json
import os

import pytest

import slop_studio.config
import slop_studio.templates


@pytest.fixture
def templates_dir(tmp_path, monkeypatch):
    """Set TEMPLATES_DIR to a temporary directory and reload modules."""
    monkeypatch.setenv("SLOP_STUDIO_TEMPLATES_DIR", str(tmp_path))
    importlib.reload(slop_studio.config)
    importlib.reload(slop_studio.templates)
    return tmp_path


def _write_meta(directory, name, **overrides):
    """Helper to write a .meta.json file."""
    meta = {
        "name": name,
        "model": "TestModel",
        "description": f"Test template {name}",
        "expected_duration": "5 seconds",
        "inputs": {
            "prompt": {
                "node_id": "6",
                "field": "text",
                "type": "required",
                "description": "Test prompt",
            }
        },
        "aspect_ratios": {
            "1:1": {"width": 1024, "height": 1024},
            "16:9": {"width": 1344, "height": 768},
        },
        "resolution_nodes": [{"node_id": "5", "width_field": "width", "height_field": "height"}],
        **overrides,
    }
    (directory / f"{name}.meta.json").write_text(json.dumps(meta))
    return meta


@pytest.mark.anyio
async def test_list_templates_returns_all(templates_dir):
    _write_meta(templates_dir, "alpha")
    _write_meta(templates_dir, "beta", model="OtherModel")

    result = await slop_studio.templates.list_templates()

    assert result["status"] == "success"
    assert len(result["templates"]) == 2
    names = [t["name"] for t in result["templates"]]
    assert "alpha" in names
    assert "beta" in names
    for t in result["templates"]:
        assert set(t.keys()) == {"name", "model", "description", "aspect_ratios", "expected_duration", "backend"}
        assert isinstance(t["aspect_ratios"], list)


@pytest.mark.anyio
async def test_list_templates_empty_directory(templates_dir):
    result = await slop_studio.templates.list_templates()

    assert result == {"status": "success", "templates": []}


@pytest.mark.anyio
async def test_list_templates_missing_directory(tmp_path, monkeypatch):
    nonexistent = str(tmp_path / "does_not_exist")
    monkeypatch.setenv("SLOP_STUDIO_TEMPLATES_DIR", nonexistent)
    importlib.reload(slop_studio.config)
    importlib.reload(slop_studio.templates)

    result = await slop_studio.templates.list_templates()

    assert result == {"status": "success", "templates": []}


@pytest.mark.anyio
async def test_list_templates_skips_invalid_meta(templates_dir):
    _write_meta(templates_dir, "valid")
    (templates_dir / "broken.meta.json").write_text("{invalid json")

    result = await slop_studio.templates.list_templates()

    assert result["status"] == "success"
    assert len(result["templates"]) == 1
    assert result["templates"][0]["name"] == "valid"


@pytest.mark.anyio
async def test_list_templates_skips_missing_required_key(templates_dir):
    _write_meta(templates_dir, "valid")
    (templates_dir / "no_name.meta.json").write_text(json.dumps({"model": "X", "description": "Y"}))

    result = await slop_studio.templates.list_templates()

    assert result["status"] == "success"
    assert len(result["templates"]) == 1
    assert result["templates"][0]["name"] == "valid"


@pytest.mark.anyio
async def test_list_templates_includes_backend_field_from_meta(templates_dir):
    _write_meta(templates_dir, "cloudy", backend="cloud")

    result = await slop_studio.templates.list_templates()

    assert result["status"] == "success"
    entry = next(t for t in result["templates"] if t["name"] == "cloudy")
    assert entry["backend"] == "cloud"


@pytest.mark.anyio
async def test_list_templates_defaults_backend_to_local_when_absent(templates_dir):
    # _write_meta does not set backend unless overridden — absent by default.
    _write_meta(templates_dir, "legacy")

    result = await slop_studio.templates.list_templates()

    assert result["status"] == "success"
    entry = next(t for t in result["templates"] if t["name"] == "legacy")
    assert entry["backend"] == "local"


@pytest.mark.anyio
async def test_starter_templates_all_declare_explicit_backend(templates_dir):
    """AC #18 canary — shipped starter templates must declare an explicit backend.

    Local GGUF templates are rejected by Comfy Cloud (VALIDATION_ERROR) and
    cloud API-node templates fail on an unmodified local ComfyUI; tagging
    every starter explicitly ("local" or "cloud") prevents silent regression
    whichever way SLOP_STUDIO_DEFAULT_BACKEND is set. "either" or absent
    means a starter would inherit the user's default — not safe.
    """
    import shutil
    from pathlib import Path

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    for meta_file in starter_dir.glob("*.meta.json"):
        shutil.copy(meta_file, templates_dir / meta_file.name)

    result = await slop_studio.templates.list_templates()

    assert result["status"] == "success"
    assert len(result["templates"]) >= 3
    for entry in result["templates"]:
        assert entry["backend"] in {"local", "cloud"}, (
            f"starter template '{entry['name']}' must declare backend=local or backend=cloud "
            f"(got: {entry['backend']!r})"
        )


def _starter_template_pairs():
    """Yield (name, meta_path, workflow_path) for every shipped starter template.

    Parametrization helper — surfaces one failing test per broken template
    rather than collapsing into a single opaque assertion.
    """
    from pathlib import Path

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    for meta_path in sorted(starter_dir.glob("*.meta.json")):
        name = meta_path.name.removesuffix(".meta.json")
        yield name, meta_path, starter_dir / f"{name}.json"


@pytest.mark.parametrize("name, meta_path, workflow_path", list(_starter_template_pairs()))
def test_starter_template_meta_matches_workflow(name, meta_path, workflow_path):
    """Every shipped starter template must have a workflow file whose nodes and
    fields match the node_id/field references declared in its sidecar.

    A silent drift between the .json and .meta.json (renamed node, stale field)
    doesn't trip the validator (which only checks meta-internal consistency) but
    would break queue_prompt at runtime. This canary catches the cross-file
    contract at CI time.
    """
    assert workflow_path.exists(), f"starter template '{name}' is missing its workflow .json"

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))

    assert meta.get("name") == name, f"meta 'name' field ({meta.get('name')!r}) must match filename stem ({name!r})"

    err = slop_studio.templates._validate_metadata(meta)
    assert err is None, f"{name}: _validate_metadata failed: {err}"

    for input_name, input_def in (meta.get("inputs") or {}).items():
        node_id = input_def["node_id"]
        field = input_def["field"]
        assert node_id in workflow, (
            f"{name}: input '{input_name}' references node_id {node_id!r}, which is not a key in {workflow_path.name}"
        )
        node_inputs = workflow[node_id].get("inputs", {})
        assert field in node_inputs, (
            f"{name}: input '{input_name}' references field {field!r} on node "
            f"{node_id}, but that field is not present in {workflow_path.name}"
        )

        for option_name, option in (input_def.get("options") or {}).items():
            for i, patch in enumerate(option.get("patches") or []):
                patch_node = patch["node_id"]
                assert patch_node in workflow, (
                    f"{name}: input '{input_name}' option '{option_name}' patches[{i}] "
                    f"references node_id {patch_node!r}, which is not a key in {workflow_path.name}"
                )
                assert patch["field"] in workflow[patch_node].get("inputs", {}), (
                    f"{name}: input '{input_name}' option '{option_name}' patches[{i}] "
                    f"targets field {patch['field']!r} on node {patch_node}, but that field "
                    f"is not present in {workflow_path.name}"
                )
                # A [node_id, slot] value rewires a link — the node it points at must exist too.
                value = patch["value"]
                if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                    assert value[0] in workflow, (
                        f"{name}: input '{input_name}' option '{option_name}' patches[{i}] "
                        f"rewires {patch['field']!r} to node {value[0]!r}, which is not a key "
                        f"in {workflow_path.name}"
                    )

    for i, res_node in enumerate(meta.get("resolution_nodes") or []):
        node_id = res_node["node_id"]
        assert node_id in workflow, (
            f"{name}: resolution_nodes[{i}] references node_id {node_id!r}, which is not a key in {workflow_path.name}"
        )
        node_inputs = workflow[node_id].get("inputs", {})
        if "field_map" in res_node:
            aspect_ratios = meta.get("aspect_ratios") or {}
            for dest_field in res_node["field_map"].values():
                assert dest_field in node_inputs, (
                    f"{name}: resolution_nodes[{i}] field_map targets field "
                    f"{dest_field!r} on node {node_id}, but that field is "
                    f"not present in {workflow_path.name}"
                )
            for src_key in res_node["field_map"]:
                for label, dims in aspect_ratios.items():
                    assert src_key in dims, (
                        f"{name}: aspect_ratios[{label!r}] is missing key "
                        f"{src_key!r} required by resolution_nodes[{i}].field_map"
                    )
        else:
            for fk in ("width_field", "height_field"):
                assert res_node[fk] in node_inputs, (
                    f"{name}: resolution_nodes[{i}].{fk} targets field "
                    f"{res_node[fk]!r} on node {node_id}, but that field is "
                    f"not present in {workflow_path.name}"
                )


@pytest.mark.parametrize(
    "name",
    ["api_openai_gpt_image_2_t2i", "api_openai_gpt_image_2_image_edit"],
)
@pytest.mark.parametrize(
    "aspect_ratio, expected_size",
    [
        ("1:1", "1024x1024"),
        ("3:2", "1536x1024"),
        ("2:3", "1024x1536"),
        ("16:9", "1536x1024"),
        ("9:16", "1024x1536"),
        ("21:9", "1536x1024"),
    ],
)
def test_gpt_image_2_aspect_ratio_injection(name, aspect_ratio, expected_size):
    """Exercise _inject_resolution against the shipped GPT Image 2 sidecars.

    Covers the field_map path for API nodes whose size input is a literal
    'WIDTHxHEIGHT' string (distinct from integer width/height pairs and from
    Gemini's 'aspect_ratio: "3:4"' convention). Keeps the sidecar → injector
    contract honest across label → size mapping changes.
    """
    from pathlib import Path

    from slop_studio.backends.local import _inject_resolution

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    meta = json.loads((starter_dir / f"{name}.meta.json").read_text(encoding="utf-8"))
    workflow = json.loads((starter_dir / f"{name}.json").read_text(encoding="utf-8"))

    _inject_resolution(workflow, meta, aspect_ratio)

    assert workflow["268"]["inputs"]["size"] == expected_size


GPT_IMAGE_2_5_TEMPLATES = [
    "api_openai_gpt_image_2_5_t2i",
    "api_openai_gpt_image_2_5_edit_1img",
    "api_openai_gpt_image_2_5_edit_2img",
]


@pytest.mark.parametrize("name", GPT_IMAGE_2_5_TEMPLATES)
def test_gpt_image_2_5_aspect_ratios_are_valid_custom_sizes(name):
    """Every aspect ratio must map to a custom size OpenAI accepts.

    OpenAIGPTImageNodeV2 rejects custom sizes that break any of these rules
    at execution time, after the job has already been queued.
    """
    from slop_studio.backends.local import _inject_resolution

    meta, workflow = _load_starter(name)
    assert workflow["271"]["inputs"]["model.size"] == "auto"
    assert len(meta["aspect_ratios"]) == 10

    for label in meta["aspect_ratios"]:
        prepared = json.loads(json.dumps(workflow))
        _inject_resolution(prepared, meta, label)
        inputs = prepared["271"]["inputs"]
        width, height = inputs["model.custom_width"], inputs["model.custom_height"]

        assert inputs["model.size"] == "Custom"
        assert width % 16 == 0 and height % 16 == 0, label
        assert max(width, height) <= 3840, label
        assert max(width, height) / min(width, height) <= 3, label
        assert 655_360 <= width * height <= 8_294_400, label
        ratio_w, ratio_h = (int(part) for part in label.split(":"))
        assert width / height == pytest.approx(ratio_w / ratio_h, rel=0.02), label


@pytest.mark.parametrize("name", GPT_IMAGE_2_5_TEMPLATES)
def test_gpt_image_2_5_enum_defaults_match_the_workflow(name):
    """The enum defaults write the values already baked into the workflow, so
    a run that passes no options submits the graph unchanged."""
    from slop_studio.backends.local import _resolve_enum_inputs

    meta, workflow = _load_starter(name)
    effective, patches = _resolve_enum_inputs(meta["inputs"], {})

    assert patches == []
    for input_name in ("model", "quality", "background"):
        field = meta["inputs"][input_name]["field"]
        assert effective[input_name] == workflow["271"]["inputs"][field]

    effective, _ = _resolve_enum_inputs(meta["inputs"], {"model": "sunburst"})
    assert effective["model"] == "gpt-image-2.5-sunburst"


NANO_BANANA_3_TEMPLATES = ["api_nano_banana_3_t2i", "api_nano_banana_3_edit_1img", "api_nano_banana_3_edit_2img"]

# GeminiNanoBanana3's aspect_ratio combo (ComfyUI v0.47.5), minus "auto".
NANO_BANANA_3_ASPECT_RATIOS = {
    "1:1",
    "2:3",
    "3:2",
    "3:4",
    "4:3",
    "4:5",
    "5:4",
    "9:16",
    "16:9",
    "21:9",
    "1:4",
    "4:1",
    "1:8",
    "8:1",
}


@pytest.mark.parametrize("name", NANO_BANANA_3_TEMPLATES)
def test_nano_banana_3_aspect_ratios_write_the_resolution_combo(name):
    """aspect_ratios mirrors the node's combo minus 'auto', which an omitted
    aspect_ratio leaves in place, and lands on the dynamic combo's dotted key."""
    from slop_studio.backends.local import _inject_resolution

    meta, workflow = _load_starter(name)
    node = workflow["1"]
    assert node["class_type"] == "GeminiNanoBanana3"
    assert node["inputs"]["resolution.aspect_ratio"] == "auto"
    assert set(meta["aspect_ratios"]) == NANO_BANANA_3_ASPECT_RATIOS

    _inject_resolution(workflow, meta, "1:8")
    assert node["inputs"]["resolution.aspect_ratio"] == "1:8"


@pytest.mark.parametrize("name", NANO_BANANA_3_TEMPLATES)
def test_nano_banana_3_enum_defaults_match_the_workflow(name):
    """A run that passes no options submits the graph unchanged."""
    from slop_studio.backends.local import _resolve_enum_inputs

    meta, workflow = _load_starter(name)
    node_inputs = workflow["1"]["inputs"]
    effective, patches = _resolve_enum_inputs(meta["inputs"], {})

    assert patches == []
    for input_name in ("resolution", "background", "thinking"):
        assert effective[input_name] == node_inputs[meta["inputs"][input_name]["field"]]
    assert set(meta["inputs"]["resolution"]["options"]) == {"1K", "2K", "4K", "8K"}


@pytest.mark.parametrize("name, references", [(n, i) for i, n in enumerate(NANO_BANANA_3_TEMPLATES)])
def test_nano_banana_3_wires_each_reference_image(name, references):
    meta, workflow = _load_starter(name)
    node_inputs = workflow["1"]["inputs"]

    wired = sorted(key for key in node_inputs if key.startswith("images."))
    assert wired == [f"images.image_{i}" for i in range(1, references + 1)]
    for i in range(1, references + 1):
        source = node_inputs[f"images.image_{i}"][0]
        assert workflow[source]["class_type"] == "LoadImage"
        assert meta["inputs"][f"image{i}"]["node_id"] == source


def _load_starter(name):
    from pathlib import Path

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    return (
        json.loads((starter_dir / f"{name}.meta.json").read_text(encoding="utf-8")),
        json.loads((starter_dir / f"{name}.json").read_text(encoding="utf-8")),
    )


@pytest.mark.parametrize(
    "name, sampler_node, seed_field, resolution_node",
    [
        ("image_krea2_turbo_t2i", "30:3", "seed", "49"),
        ("image_krea2_turbo_style_reference", "30:63", "noise_seed", "71"),
    ],
)
def test_krea2_resolution_and_seed_wiring(name, sampler_node, seed_field, resolution_node):
    """The Krea-2 sidecars drive a ResolutionSelector, not integer width/height.

    `aspect_ratio` sets the selector's combo and the `resolution` enum its
    megapixel budget, which must stay inside Krea 2's supported 1K-2K range.
    """
    from slop_studio.backends.local import _inject_resolution, _resolve_enum_inputs

    meta, workflow = _load_starter(name)

    _inject_resolution(workflow, meta, "16:9")
    assert workflow[resolution_node]["inputs"]["aspect_ratio"] == "16:9 (Widescreen)"

    megapixels = [o["value"] for o in meta["inputs"]["resolution"]["options"].values()]
    assert min(megapixels) >= 1.0 and max(megapixels) <= 2.0

    effective, patches = _resolve_enum_inputs(meta["inputs"], {"resolution": "2k"})
    assert effective["resolution"] == 2.0
    assert patches == []

    assert seed_field in workflow[sampler_node]["inputs"]
    assert meta["inputs"]["seed"]["node_id"] == sampler_node
    assert meta["inputs"]["seed"]["field"] == seed_field


def test_krea2_t2i_style_enum_rewires_the_sampler_onto_the_lora():
    """The CustomCombo selector that appends trigger words in the editor does
    not run over the API, so the sidecar carries the trigger words itself and
    the sampler is rewired onto the LoRA loader per style."""
    from slop_studio.backends.local import _apply_patches, _resolve_enum_inputs

    meta, workflow = _load_starter("image_krea2_turbo_t2i")

    # Shipped default: the bare checkpoint, LoRA loader unreachable.
    assert workflow["30:3"]["inputs"]["model"] == ["30:10", 0]

    effective, patches = _resolve_enum_inputs(meta["inputs"], {"prompt": "a martini glass", "style": "darkbrush"})
    _apply_patches(workflow, patches)

    assert effective["style"] == "krea2_darkbrush.safetensors"
    assert effective["prompt"] == "a martini glass, monochrome ink wash style"
    assert workflow["30:3"]["inputs"]["model"] == ["30:15", 0]

    # Every style option names a LoRA the template also declares a download for.
    declared = {entry["filename"] for entry in meta["model_requirements"]}
    for option_name, option in meta["inputs"]["style"]["options"].items():
        if option_name == "none":
            assert option == {}
            continue
        assert option["value"] in declared, f"style '{option_name}' has no model_requirements entry"
        assert option["prompt_suffix"]


def test_krea2_templates_share_encoder_and_vae_downloads():
    """The two Krea-2 templates are sold as sharing everything but the
    checkpoint and LoRA — keep that claim honest."""
    t2i_meta, _ = _load_starter("image_krea2_turbo_t2i")
    ref_meta, _ = _load_starter("image_krea2_turbo_style_reference")

    def by_name(meta):
        return {entry["filename"]: entry["url"] for entry in meta["model_requirements"]}

    shared = set(by_name(t2i_meta)) & set(by_name(ref_meta))
    assert shared == {"qwen3vl_4b_fp8_scaled.safetensors", "qwen_image_vae.safetensors"}
    for filename in shared:
        assert by_name(t2i_meta)[filename] == by_name(ref_meta)[filename]


FLUX3_KLEIN_TEMPLATES = [
    f"image_flux3_klein_{variant}_{kind}"
    for variant in ("base", "distilled")
    for kind in ("t2i", "edit_1img", "edit_2img")
]
FLUX3_API_TEMPLATES = ["api_flux3_image_t2i", "api_flux3_image_edit_1img", "api_flux3_image_edit_2img"]


@pytest.mark.parametrize("name", FLUX3_KLEIN_TEMPLATES)
def test_flux3_klein_prompt_upsampling_switch(name):
    """Upsampling defaults on and the shipped graph already routes through the
    upsampler; 'off' flips the lazy switch onto the raw prompt string, so the
    upsampler is never loaded."""
    from slop_studio.backends.local import _resolve_enum_inputs

    meta, workflow = _load_starter(name)
    upsampling = meta["inputs"]["prompt_upsampling"]
    switch = workflow[upsampling["node_id"]]
    assert switch["class_type"] == "ComfySwitchNode"
    assert workflow[switch["inputs"]["on_true"][0]]["class_type"] == "TextGenerate"
    assert switch["inputs"]["on_false"][0] == meta["inputs"]["prompt"]["node_id"]

    effective, patches = _resolve_enum_inputs(meta["inputs"], {})
    assert patches == []
    assert effective["prompt_upsampling"] is switch["inputs"]["switch"] is True

    effective, _ = _resolve_enum_inputs(meta["inputs"], {"prompt_upsampling": "off"})
    assert effective["prompt_upsampling"] is False


@pytest.mark.parametrize("name", FLUX3_KLEIN_TEMPLATES)
def test_flux3_klein_upsampler_system_prompt_is_not_double_escaped(name):
    """Upstream's edit templates ship the system prompt with an extra escape
    layer; the upsampler must get real paragraph breaks and quotes."""
    meta, workflow = _load_starter(name)
    upsampler = workflow[meta["inputs"]["prompt_upsampling"]["node_id"]]["inputs"]["on_true"][0]
    system_prompt = workflow[workflow[upsampler]["inputs"]["system_prompt"][0]]["inputs"]["value"]

    assert "\n" in system_prompt
    assert "\\n\\n" not in system_prompt
    assert '\\"' not in system_prompt


@pytest.mark.parametrize("name", FLUX3_KLEIN_TEMPLATES)
def test_flux3_klein_requirements_cover_every_loaded_file(name):
    """Every file a loader names is declared for download, and the gated BFL
    files ask for the Hugging Face token."""
    meta, workflow = _load_starter(name)
    declared = {entry["filename"]: entry for entry in meta["model_requirements"]}

    loaded = set()
    for node in workflow.values():
        for field in ("unet_name", "clip_name", "vae_name"):
            if field in node["inputs"]:
                loaded.add(node["inputs"][field])
    assert loaded == set(declared)

    for entry in declared.values():
        if "black-forest-labs/" in entry["url"]:
            assert entry.get("auth") == "huggingface", entry["filename"]


def test_flux3_klein_templates_share_everything_but_the_checkpoint():
    def by_name(name):
        meta, _ = _load_starter(name)
        return {entry["filename"]: entry for entry in meta["model_requirements"]}

    shared = set.intersection(*(set(by_name(name)) for name in FLUX3_KLEIN_TEMPLATES))
    assert shared == {
        "qwen3vl_4b_int8_convrot.safetensors",
        "qwen3.5_9b_flux3_prompt_upsampler_w4a8.safetensors",
        "flux2-vae.safetensors",
    }
    for filename in shared:
        assert len({str(by_name(name)[filename]) for name in FLUX3_KLEIN_TEMPLATES}) == 1, filename

    # The VAE is the same entry the Ideogram 4 starter declares, so an install is reused.
    ideogram_meta, _ = _load_starter("image_ideogram4_t2i")
    ideogram_vae = next(e for e in ideogram_meta["model_requirements"] if e["filename"] == "flux2-vae.safetensors")
    assert by_name(FLUX3_KLEIN_TEMPLATES[0])["flux2-vae.safetensors"] == ideogram_vae


@pytest.mark.parametrize("name", [n for n in FLUX3_KLEIN_TEMPLATES if "edit_2img" in n])
def test_flux3_klein_two_image_edit_feeds_both_references(name):
    meta, workflow = _load_starter(name)
    image_nodes = [meta["inputs"][key]["node_id"] for key in ("image1", "image2")]

    for class_type in ("ReferenceMultiLatent", "BatchImagesNode"):
        node = next(n for n in workflow.values() if n["class_type"] == class_type)
        assert [node["inputs"][f"images.image{i}"] for i in range(2)] == [[nid, 0] for nid in image_nodes]


def test_flux3_klein_mix_runs_the_rounds_single_cell_graph():
    """The Mix template is the Generated Horror rounds' single-cell path: the
    pack's three classes, both captions encoded verbatim (no upsampler), t
    0.5 in Flux3 Values by default, and the rounds' fixed sampler settings."""
    meta, workflow = _load_starter("image_flux3_klein_distilled_mix2")
    classes = [node["class_type"] for node in workflow.values()]

    assert classes.count("Flux3EncodeMarked") == 2
    assert {"Flux3Values", "Flux3Mix"} <= set(classes)
    assert not {"TextGenerate", "ComfySwitchNode", "Flux3Strip"} & set(classes)
    assert workflow["2"]["inputs"]["clip_name"] == "qwen3vl_4b_bf16.safetensors"

    assert workflow["18"]["inputs"]["values"] == "0.5"
    assert workflow["18"]["inputs"]["pairing"] == "mix2"
    mix = workflow["13"]["inputs"]
    assert (mix["weight_1"], mix["weight_2"]) == (["18", 0], ["18", 1])
    assert (mix["conditioning_1"], mix["conditioning_2"]) == (["4", 0], ["10", 0])

    sampler = workflow["7"]["inputs"]
    assert (sampler["steps"], sampler["cfg"], sampler["sampler_name"], sampler["scheduler"]) == (
        16,
        1,
        "euler",
        "simple",
    )
    assert sampler["positive"] == ["13", 0]

    declared = {entry["filename"]: entry for entry in meta["model_requirements"]}
    loaded = {
        node["inputs"][field]
        for node in workflow.values()
        for field in ("unet_name", "clip_name", "vae_name")
        if field in node["inputs"]
    }
    assert loaded == set(declared)
    for entry in declared.values():
        assert "/black-forest-labs/" in entry["url"], entry["filename"]
        assert entry.get("auth") == "huggingface", entry["filename"]

    assert set(meta["inputs"]) == {"prompt_1", "prompt_2", "seed", "t"}
    t = meta["inputs"]["t"]
    assert {k: v for k, v in t.items() if k != "description"} == {
        "node_id": "18",
        "field": "values",
        "type": "optional",
        "input_type": "number",
        "minimum": 0,
        "maximum": 1,
        "decimals": 2,
        "default": 0.5,
        "as_string": True,
    }
    # The default injects the string the graph already ships, so omitting t
    # reproduces the rounds' cell.
    from slop_studio.backends.local import _resolve_number_inputs

    assert _resolve_number_inputs(meta["inputs"], {})["t"] == workflow["18"]["inputs"]["values"]
    assert list(meta["aspect_ratios"]) == ["1:1"]


def test_only_the_mix_starter_declares_a_number_input():
    """Every starter's number inputs pass the validator (the meta/workflow
    canary above runs it), and the Mix template is the only one with any."""
    from pathlib import Path

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    with_numbers = set()
    for meta_path in sorted(starter_dir.glob("*.meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert slop_studio.templates._validate_metadata(meta) is None, meta_path.name
        if any(d.get("input_type") == "number" for d in (meta.get("inputs") or {}).values()):
            with_numbers.add(meta["name"])

    assert with_numbers == {"image_flux3_klein_distilled_mix2"}


@pytest.mark.parametrize("name", FLUX3_API_TEMPLATES)
def test_flux3_api_templates_offer_every_fixed_aspect_ratio(name):
    """aspect_ratios mirrors the node's combo minus 'auto', which is what an
    omitted aspect_ratio leaves in place."""
    from slop_studio.backends.local import _inject_resolution, _resolve_enum_inputs

    meta, workflow = _load_starter(name)
    node = workflow["1"]
    assert node["class_type"] == "Flux3ImageNode"
    assert node["inputs"]["aspect_ratio"] == "auto"
    assert len(meta["aspect_ratios"]) == 15

    _inject_resolution(workflow, meta, "9:21")
    assert node["inputs"]["aspect_ratio"] == "9:21"

    effective, patches = _resolve_enum_inputs(meta["inputs"], {})
    assert patches == []
    assert effective["resolution"] == node["inputs"]["resolution"] == "1K"
    assert effective["grounding"] is node["inputs"]["grounding"] is True


@pytest.mark.anyio
async def test_get_template_returns_full_metadata(templates_dir):
    meta = _write_meta(templates_dir, "mytemplate")

    result = await slop_studio.templates.get_template("mytemplate")

    assert result["status"] == "success"
    assert result["name"] == "mytemplate"
    assert result["model"] == meta["model"]
    assert result["inputs"] == meta["inputs"]
    assert result["aspect_ratios"] == meta["aspect_ratios"]
    assert result["resolution_nodes"] == meta["resolution_nodes"]


@pytest.mark.anyio
async def test_get_template_surfaces_backend_when_present(templates_dir):
    _write_meta(templates_dir, "flex", backend="either")

    result = await slop_studio.templates.get_template("flex")

    assert result["status"] == "success"
    assert result["backend"] == "either"


@pytest.mark.anyio
async def test_get_template_surfaces_output_keys_when_present(templates_dir):
    _write_meta(templates_dir, "multi", output_keys=["images", "audio"])

    result = await slop_studio.templates.get_template("multi")

    assert result["status"] == "success"
    assert result["output_keys"] == ["images", "audio"]


@pytest.mark.anyio
async def test_get_template_surfaces_cloud_estimate_credits_when_present(templates_dir):
    _write_meta(templates_dir, "pricey", cloud_estimate_credits=12)

    result = await slop_studio.templates.get_template("pricey")

    assert result["status"] == "success"
    assert result["cloud_estimate_credits"] == 12
    assert isinstance(result["cloud_estimate_credits"], int)


@pytest.mark.anyio
async def test_get_template_defaults_backend_to_local_when_absent(templates_dir):
    _write_meta(templates_dir, "legacy")

    result = await slop_studio.templates.get_template("legacy")

    assert result["status"] == "success"
    assert result["backend"] == "local"


@pytest.mark.anyio
async def test_get_template_does_not_normalize_output_keys_when_absent(templates_dir):
    _write_meta(templates_dir, "legacy")

    result = await slop_studio.templates.get_template("legacy")

    assert result["status"] == "success"
    assert "output_keys" not in result
    assert "cloud_estimate_credits" not in result


@pytest.mark.anyio
async def test_get_template_not_found(templates_dir):
    result = await slop_studio.templates.get_template("nonexistent")

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "nonexistent" in result["error"]
    assert result["retry_suggested"] is False


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_name",
    [
        "../evil",
        "foo/bar",
        ".hidden",
        "a..b",
        "",
        "   ",
    ],
)
async def test_get_template_rejects_path_traversal(templates_dir, bad_name):
    result = await slop_studio.templates.get_template(bad_name)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False


SAMPLE_WORKFLOW = {
    "6": {"inputs": {"text": ""}, "class_type": "CLIPTextEncode"},
    "47": {"inputs": {"width": 1024, "height": 1024}, "class_type": "EmptyLatentImage"},
}

SAMPLE_METADATA = {
    "name": "test_template",
    "model": "test-model",
    "description": "A test template",
    "inputs": {"prompt": {"node_id": "6", "field": "text", "type": "required", "description": "Text prompt"}},
    "aspect_ratios": {"1:1": {"width": 1024, "height": 1024}},
    "resolution_nodes": [{"node_id": "47", "width_field": "width", "height_field": "height"}],
    "expected_duration": "10 seconds",
}


def _sample_meta(**overrides):
    """Return a copy of SAMPLE_METADATA with overrides."""
    meta = {**SAMPLE_METADATA, **overrides}
    return meta


# ── add_template tests ──


@pytest.mark.anyio
async def test_add_template_creates_files(templates_dir):
    result = await slop_studio.templates.add_template("new_tpl", SAMPLE_WORKFLOW, _sample_meta())

    assert result["status"] == "success"
    assert result["name"] == "new_tpl"
    assert (templates_dir / "new_tpl.json").exists()
    assert (templates_dir / "new_tpl.meta.json").exists()
    workflow = json.loads((templates_dir / "new_tpl.json").read_text())
    assert workflow == SAMPLE_WORKFLOW
    meta = json.loads((templates_dir / "new_tpl.meta.json").read_text())
    assert meta["name"] == "new_tpl"
    assert meta["model"] == "test-model"


@pytest.mark.anyio
async def test_add_template_returns_success(templates_dir):
    result = await slop_studio.templates.add_template("foo", SAMPLE_WORKFLOW, _sample_meta())

    assert result == {"status": "success", "name": "foo", "message": "Template 'foo' added"}


@pytest.mark.anyio
@pytest.mark.parametrize("bad_name", ["../evil", "foo/bar", ".hidden", "a..b", "", "   "])
async def test_add_template_rejects_bad_names(templates_dir, bad_name):
    result = await slop_studio.templates.add_template(bad_name, SAMPLE_WORKFLOW, _sample_meta())

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False


@pytest.mark.anyio
async def test_add_template_rejects_empty_name(templates_dir):
    result = await slop_studio.templates.add_template("", SAMPLE_WORKFLOW, _sample_meta())

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "empty" in result["error"].lower()


@pytest.mark.anyio
async def test_add_template_rejects_existing(templates_dir):
    _write_meta(templates_dir, "existing")
    (templates_dir / "existing.json").write_text("{}")

    result = await slop_studio.templates.add_template("existing", SAMPLE_WORKFLOW, _sample_meta())

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "already exists" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_missing_meta_fields(templates_dir):
    result = await slop_studio.templates.add_template("bad_meta", SAMPLE_WORKFLOW, {"description": "no model"})

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "model" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_invalid_input_definition(templates_dir):
    meta = _sample_meta(inputs={"prompt": {"field": "text"}})  # missing node_id

    result = await slop_studio.templates.add_template("bad_input", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "node_id" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_invalid_resolution_nodes(templates_dir):
    meta = _sample_meta(resolution_nodes=[{"node_id": "5"}])  # missing width_field, height_field

    result = await slop_studio.templates.add_template("bad_res", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "width_field" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_invalid_aspect_ratios(templates_dir):
    meta = _sample_meta(aspect_ratios={"1:1": {"width": "not_int", "height": 1024}})

    result = await slop_studio.templates.add_template("bad_ar", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "integer" in result["error"].lower()


# ── field_map resolution_nodes (Gemini-style API nodes) ──


@pytest.mark.anyio
async def test_add_template_accepts_field_map_resolution_nodes(templates_dir):
    meta = _sample_meta(
        aspect_ratios={"1:1": {"aspect_ratio": "1:1"}, "16:9": {"aspect_ratio": "16:9"}},
        resolution_nodes=[{"node_id": "35", "field_map": {"aspect_ratio": "aspect_ratio"}}],
    )

    result = await slop_studio.templates.add_template("ok_fieldmap", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"


@pytest.mark.anyio
async def test_add_template_rejects_field_map_with_legacy_fields(templates_dir):
    meta = _sample_meta(
        aspect_ratios={"1:1": {"aspect_ratio": "1:1"}},
        resolution_nodes=[
            {
                "node_id": "35",
                "field_map": {"aspect_ratio": "aspect_ratio"},
                "width_field": "width",
                "height_field": "height",
            }
        ],
    )

    result = await slop_studio.templates.add_template("bad_mixed", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert "pick one mode" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_empty_field_map(templates_dir):
    meta = _sample_meta(
        aspect_ratios={"1:1": {"aspect_ratio": "1:1"}},
        resolution_nodes=[{"node_id": "35", "field_map": {}}],
    )

    result = await slop_studio.templates.add_template("bad_empty_fm", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert "non-empty" in result["error"]


@pytest.mark.anyio
async def test_add_template_accepts_aspect_ratios_without_width_height(templates_dir):
    meta = _sample_meta(
        aspect_ratios={"3:4": {"aspect_ratio": "3:4"}},
        resolution_nodes=[{"node_id": "35", "field_map": {"aspect_ratio": "aspect_ratio"}}],
    )

    result = await slop_studio.templates.add_template("ok_no_wh", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"


# ── Story 6.6: backend / output_keys / cloud_estimate_credits validation ──


@pytest.mark.anyio
@pytest.mark.parametrize("backend_value", ["local", "cloud", "either"])
async def test_add_template_accepts_valid_backend(templates_dir, backend_value):
    meta = _sample_meta(backend=backend_value)

    result = await slop_studio.templates.add_template(f"bk_{backend_value}", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"
    on_disk = json.loads((templates_dir / f"bk_{backend_value}.meta.json").read_text())
    assert on_disk["backend"] == backend_value


@pytest.mark.anyio
async def test_add_template_rejects_invalid_backend(templates_dir):
    meta = _sample_meta(backend="kloud")

    result = await slop_studio.templates.add_template("bad_backend", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "backend" in result["error"]
    assert "local" in result["error"] and "cloud" in result["error"] and "either" in result["error"]
    assert not (templates_dir / "bad_backend.json").exists()
    assert not (templates_dir / "bad_backend.meta.json").exists()


@pytest.mark.anyio
async def test_add_template_rejects_non_string_backend(templates_dir):
    meta = _sample_meta(backend=42)

    result = await slop_studio.templates.add_template("num_backend", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "backend" in result["error"]


@pytest.mark.anyio
async def test_add_template_accepts_output_keys(templates_dir):
    meta = _sample_meta(output_keys=["images"])

    result = await slop_studio.templates.add_template("ok_single", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"
    on_disk = json.loads((templates_dir / "ok_single.meta.json").read_text())
    assert on_disk["output_keys"] == ["images"]


@pytest.mark.anyio
async def test_add_template_accepts_output_keys_multiple(templates_dir):
    meta = _sample_meta(output_keys=["images", "audio"])

    result = await slop_studio.templates.add_template("ok_multi", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"
    on_disk = json.loads((templates_dir / "ok_multi.meta.json").read_text())
    assert on_disk["output_keys"] == ["images", "audio"]


@pytest.mark.anyio
async def test_add_template_rejects_empty_output_keys(templates_dir):
    meta = _sample_meta(output_keys=[])

    result = await slop_studio.templates.add_template("ok_empty", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "output_keys" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_output_keys_non_list(templates_dir):
    meta = _sample_meta(output_keys="images")

    result = await slop_studio.templates.add_template("ok_str", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "output_keys" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_output_keys_non_string_entry(templates_dir):
    meta = _sample_meta(output_keys=[42])

    result = await slop_studio.templates.add_template("ok_int_entry", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "output_keys" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_output_keys_empty_string_entry(templates_dir):
    meta = _sample_meta(output_keys=[""])

    result = await slop_studio.templates.add_template("ok_blank_entry", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "output_keys" in result["error"]


@pytest.mark.anyio
@pytest.mark.parametrize("credits_value", [12, 12.5, 0])
async def test_add_template_accepts_valid_cloud_estimate_credits(templates_dir, credits_value):
    meta = _sample_meta(cloud_estimate_credits=credits_value)

    result = await slop_studio.templates.add_template(f"cr_{type(credits_value).__name__}", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"
    on_disk = json.loads((templates_dir / f"cr_{type(credits_value).__name__}.meta.json").read_text())
    assert on_disk["cloud_estimate_credits"] == credits_value
    assert type(on_disk["cloud_estimate_credits"]) is type(credits_value)


@pytest.mark.anyio
async def test_add_template_rejects_negative_cloud_estimate_credits(templates_dir):
    meta = _sample_meta(cloud_estimate_credits=-1)

    result = await slop_studio.templates.add_template("cr_neg", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "cloud_estimate_credits" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_cloud_estimate_credits_bool(templates_dir):
    # bool is a subclass of int in Python — the aspect_ratio pattern
    # explicitly excludes bool, and so must this validator.
    meta = _sample_meta(cloud_estimate_credits=True)

    result = await slop_studio.templates.add_template("cr_bool", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "cloud_estimate_credits" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_cloud_estimate_credits_string(templates_dir):
    meta = _sample_meta(cloud_estimate_credits="12")

    result = await slop_studio.templates.add_template("cr_str", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "cloud_estimate_credits" in result["error"]


# ── model_requirements validation ──


_VALID_MODEL_REQ = {
    "filename": "flux-2-klein-9b-Q8_0.gguf",
    "subfolder": "unet",
    "url": "https://huggingface.co/example/flux-2-klein-9b-Q8_0.gguf",
    "sha256": "a" * 64,
    "size_bytes": 9876543210,
    "auth": "huggingface",
}


@pytest.mark.anyio
async def test_add_template_accepts_valid_model_requirements(templates_dir):
    meta = _sample_meta(model_requirements=[dict(_VALID_MODEL_REQ)])

    result = await slop_studio.templates.add_template("ok_mr_full", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"
    on_disk = json.loads((templates_dir / "ok_mr_full.meta.json").read_text())
    assert on_disk["model_requirements"][0]["filename"] == _VALID_MODEL_REQ["filename"]


@pytest.mark.anyio
async def test_add_template_accepts_minimal_model_requirements(templates_dir):
    meta = _sample_meta(
        model_requirements=[
            {
                "filename": "model.safetensors",
                "subfolder": "checkpoints",
                "url": "https://example.com/model.safetensors",
            }
        ]
    )

    result = await slop_studio.templates.add_template("ok_mr_min", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"


@pytest.mark.anyio
async def test_add_template_accepts_empty_model_requirements(templates_dir):
    meta = _sample_meta(model_requirements=[])

    result = await slop_studio.templates.add_template("ok_mr_empty", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"


@pytest.mark.anyio
async def test_add_template_rejects_model_requirements_non_list(templates_dir):
    meta = _sample_meta(model_requirements={"filename": "foo"})

    result = await slop_studio.templates.add_template("bad_mr_obj", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "model_requirements" in result["error"]


@pytest.mark.anyio
@pytest.mark.parametrize("missing_field", ["filename", "subfolder", "url"])
async def test_add_template_rejects_model_requirements_missing_required_field(templates_dir, missing_field):
    entry = dict(_VALID_MODEL_REQ)
    del entry[missing_field]
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template(f"bad_mr_no_{missing_field}", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert missing_field in result["error"]


@pytest.mark.anyio
@pytest.mark.parametrize("empty_field", ["filename", "subfolder", "url"])
async def test_add_template_rejects_model_requirements_empty_required_field(templates_dir, empty_field):
    entry = dict(_VALID_MODEL_REQ)
    entry[empty_field] = ""
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template(f"bad_mr_empty_{empty_field}", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert empty_field in result["error"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "field, bad_value",
    [
        ("filename", "../evil.gguf"),
        ("filename", "sub/evil.gguf"),
        ("filename", "sub\\evil.gguf"),
        ("subfolder", "../unet"),
        ("subfolder", "unet/sub"),
        ("subfolder", "unet\\sub"),
    ],
)
async def test_add_template_rejects_model_requirements_path_traversal(templates_dir, field, bad_value):
    entry = dict(_VALID_MODEL_REQ)
    entry[field] = bad_value
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_mr_traversal", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert field in result["error"]
    assert not (templates_dir / "bad_mr_traversal.meta.json").exists()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com/model.gguf",
        "ftp://example.com/model.gguf",
        "//example.com/model.gguf",
        "example.com/model.gguf",
    ],
)
async def test_add_template_rejects_non_https_url(templates_dir, bad_url):
    """Plain HTTP (or any non-https scheme) must be rejected at write time so
    auth tokens can never be sent over an insecure transport."""
    entry = dict(_VALID_MODEL_REQ)
    entry["url"] = bad_url
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_scheme", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "https://" in result["error"]
    assert not (templates_dir / "bad_scheme.meta.json").exists()


@pytest.mark.anyio
async def test_add_template_rejects_model_requirements_filename_with_nul(templates_dir):
    """NUL byte in filename → invalid_inputs (control-character rejection)."""
    entry = dict(_VALID_MODEL_REQ)
    entry["filename"] = "model\x00.gguf"
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_mr_nul_fn", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "filename" in result["error"]
    assert "control" in result["error"].lower()
    assert not (templates_dir / "bad_mr_nul_fn.meta.json").exists()


@pytest.mark.anyio
async def test_add_template_rejects_model_requirements_subfolder_with_control_char(templates_dir):
    """Control byte (\\x01) in subfolder → invalid_inputs."""
    entry = dict(_VALID_MODEL_REQ)
    entry["subfolder"] = "unet\x01"
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_mr_ctl_sub", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "subfolder" in result["error"]
    assert "control" in result["error"].lower()
    assert not (templates_dir / "bad_mr_ctl_sub.meta.json").exists()


@pytest.mark.anyio
async def test_add_template_rejects_model_requirements_subfolder_dot(templates_dir):
    """``subfolder == "."`` would resolve to models_dir/ root → reject."""
    entry = dict(_VALID_MODEL_REQ)
    entry["subfolder"] = "."
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_mr_dot_sub", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "subfolder" in result["error"]
    assert not (templates_dir / "bad_mr_dot_sub.meta.json").exists()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_sha",
    [
        "a" * 63,  # too short
        "a" * 65,  # too long
        "g" * 64,  # not hex
        "Z" * 64,  # not hex
        12345,  # not a string
    ],
)
async def test_add_template_rejects_model_requirements_bad_sha256(templates_dir, bad_sha):
    entry = dict(_VALID_MODEL_REQ)
    entry["sha256"] = bad_sha
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_mr_sha", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "sha256" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_model_requirements_negative_size_bytes(templates_dir):
    entry = dict(_VALID_MODEL_REQ)
    entry["size_bytes"] = -1
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_mr_neg_size", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "size_bytes" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_model_requirements_bool_size_bytes(templates_dir):
    # bool is a subclass of int — explicitly reject it (mirrors cloud_estimate_credits).
    entry = dict(_VALID_MODEL_REQ)
    entry["size_bytes"] = True
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_mr_bool_size", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "size_bytes" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_model_requirements_bad_auth(templates_dir):
    entry = dict(_VALID_MODEL_REQ)
    entry["auth"] = "google"
    meta = _sample_meta(model_requirements=[entry])

    result = await slop_studio.templates.add_template("bad_mr_auth", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "auth" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_model_requirements_non_dict_entry(templates_dir):
    meta = _sample_meta(model_requirements=["not a dict"])

    result = await slop_studio.templates.add_template("bad_mr_str_entry", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "model_requirements" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_invalid_metadata_writes_no_file(templates_dir):
    """AC #11 canary — rejected add_template leaves the filesystem untouched."""
    meta = _sample_meta(backend="banana")

    result = await slop_studio.templates.add_template("ghost", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert not (templates_dir / "ghost.json").exists()
    assert not (templates_dir / "ghost.meta.json").exists()


@pytest.mark.anyio
async def test_add_template_rejects_non_dict_workflow(templates_dir):
    result = await slop_studio.templates.add_template("bad_wf", "not a dict", _sample_meta())

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "workflow_json must be a JSON object" in result["error"]


@pytest.mark.anyio
async def test_add_template_then_list_shows_it(templates_dir):
    await slop_studio.templates.add_template("new_one", SAMPLE_WORKFLOW, _sample_meta())

    result = await slop_studio.templates.list_templates()

    assert result["status"] == "success"
    names = [t["name"] for t in result["templates"]]
    assert "new_one" in names


@pytest.mark.anyio
async def test_add_template_storage_error(templates_dir, monkeypatch):
    from pathlib import Path

    original_write_text = Path.write_text

    def failing_write_text(self, *args, **kwargs):
        if self.suffix == ".json" and "meta" not in self.name:
            raise OSError("disk full")
        return original_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", failing_write_text)

    result = await slop_studio.templates.add_template("fail_tpl", SAMPLE_WORKFLOW, _sample_meta())

    assert result["status"] == "error"
    assert result["error_type"] == "storage_error"
    assert result["retry_suggested"] is True


# ── update_template tests ──


@pytest.mark.anyio
async def test_update_template_overwrites_files(templates_dir):
    _write_meta(templates_dir, "existing")
    (templates_dir / "existing.json").write_text(json.dumps({"old": True}))

    new_workflow = {"new": True}
    new_meta = _sample_meta(description="Updated description")
    result = await slop_studio.templates.update_template("existing", new_workflow, new_meta)

    assert result["status"] == "success"
    workflow = json.loads((templates_dir / "existing.json").read_text())
    assert workflow == new_workflow
    meta = json.loads((templates_dir / "existing.meta.json").read_text())
    assert meta["description"] == "Updated description"


@pytest.mark.anyio
async def test_update_template_workflow_only(templates_dir):
    original_meta = _write_meta(templates_dir, "wf_only")
    (templates_dir / "wf_only.json").write_text(json.dumps({"old": True}))

    result = await slop_studio.templates.update_template("wf_only", workflow_json={"new": True})

    assert result["status"] == "success"
    workflow = json.loads((templates_dir / "wf_only.json").read_text())
    assert workflow == {"new": True}
    # Meta unchanged
    meta = json.loads((templates_dir / "wf_only.meta.json").read_text())
    assert meta["description"] == original_meta["description"]


@pytest.mark.anyio
async def test_update_template_metadata_only(templates_dir):
    _write_meta(templates_dir, "meta_only")
    (templates_dir / "meta_only.json").write_text(json.dumps({"original": True}))

    new_meta = _sample_meta(description="New desc")
    result = await slop_studio.templates.update_template("meta_only", metadata=new_meta)

    assert result["status"] == "success"
    # Workflow unchanged
    workflow = json.loads((templates_dir / "meta_only.json").read_text())
    assert workflow == {"original": True}
    meta = json.loads((templates_dir / "meta_only.meta.json").read_text())
    assert meta["description"] == "New desc"


@pytest.mark.anyio
async def test_update_template_nonexistent(templates_dir):
    result = await slop_studio.templates.update_template("nope", workflow_json={"a": 1})

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "not found" in result["error"]


@pytest.mark.anyio
@pytest.mark.parametrize("bad_name", ["../evil", "foo/bar", ".hidden", "a..b", "", "   "])
async def test_update_template_rejects_bad_names(templates_dir, bad_name):
    result = await slop_studio.templates.update_template(bad_name, workflow_json={"a": 1})

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"


@pytest.mark.anyio
async def test_update_template_requires_at_least_one(templates_dir):
    _write_meta(templates_dir, "existing")

    result = await slop_studio.templates.update_template("existing")

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "At least one" in result["error"]


@pytest.mark.anyio
async def test_update_template_rejects_invalid_new_field_without_mutating_disk(templates_dir):
    """AC #12 — invalid update must reject cleanly without mutating on-disk meta."""
    _write_meta(templates_dir, "existing")
    original_meta = json.loads((templates_dir / "existing.meta.json").read_text())

    result = await slop_studio.templates.update_template(
        "existing",
        metadata=_sample_meta(backend="kloud"),
    )

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "backend" in result["error"]
    on_disk = json.loads((templates_dir / "existing.meta.json").read_text())
    assert "backend" not in on_disk
    assert on_disk == original_meta


@pytest.mark.anyio
async def test_mcp_tools_registered():
    import slop_studio.server

    importlib.reload(slop_studio.config)
    importlib.reload(slop_studio.templates)
    importlib.reload(slop_studio.server)
    from slop_studio.server import mcp

    tools = await mcp.list_tools()
    tool_names = [t.name for t in tools]
    assert "list_templates" in tool_names
    assert "get_template" in tool_names
    assert "add_template" in tool_names
    assert "update_template" in tool_names
    assert "delete_template" in tool_names
    assert "open_gallery" in tool_names


# ── delete_template tests ──


@pytest.mark.anyio
async def test_delete_template_removes_files(templates_dir):
    _write_meta(templates_dir, "to_delete")
    (templates_dir / "to_delete.json").write_text(json.dumps(SAMPLE_WORKFLOW))

    result = await slop_studio.templates.delete_template("to_delete")

    assert result["status"] == "success"
    assert not (templates_dir / "to_delete.json").exists()
    assert not (templates_dir / "to_delete.meta.json").exists()


@pytest.mark.anyio
async def test_delete_template_returns_success(templates_dir):
    _write_meta(templates_dir, "del_me")
    (templates_dir / "del_me.json").write_text(json.dumps(SAMPLE_WORKFLOW))

    result = await slop_studio.templates.delete_template("del_me")

    assert result == {"status": "success", "name": "del_me", "message": "Template 'del_me' deleted"}


@pytest.mark.anyio
async def test_delete_template_nonexistent(templates_dir):
    result = await slop_studio.templates.delete_template("nonexistent")

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "not found" in result["error"]
    assert result["retry_suggested"] is False


@pytest.mark.anyio
@pytest.mark.parametrize("bad_name", ["../evil", "foo/bar", ".hidden", "a..b", "", "   "])
async def test_delete_template_rejects_bad_names(templates_dir, bad_name):
    result = await slop_studio.templates.delete_template(bad_name)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False


@pytest.mark.anyio
async def test_delete_template_then_list_excludes_it(templates_dir):
    _write_meta(templates_dir, "keep_me")
    (templates_dir / "keep_me.json").write_text(json.dumps(SAMPLE_WORKFLOW))
    _write_meta(templates_dir, "remove_me")
    (templates_dir / "remove_me.json").write_text(json.dumps(SAMPLE_WORKFLOW))

    await slop_studio.templates.delete_template("remove_me")
    result = await slop_studio.templates.list_templates()

    names = [t["name"] for t in result["templates"]]
    assert "keep_me" in names
    assert "remove_me" not in names


@pytest.mark.anyio
async def test_delete_template_meta_only_succeeds(templates_dir):
    _write_meta(templates_dir, "meta_only")
    # No .json file — broken-template state

    result = await slop_studio.templates.delete_template("meta_only")

    assert result["status"] == "success"
    assert not (templates_dir / "meta_only.meta.json").exists()


@pytest.mark.anyio
async def test_delete_template_storage_error(templates_dir, monkeypatch):
    from pathlib import Path

    _write_meta(templates_dir, "fail_del")
    (templates_dir / "fail_del.json").write_text(json.dumps(SAMPLE_WORKFLOW))

    original_unlink = Path.unlink

    def failing_unlink(self, *args, **kwargs):
        if self.name == "fail_del.meta.json":
            raise OSError("permission denied")
        return original_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", failing_unlink)

    result = await slop_studio.templates.delete_template("fail_del")

    assert result["status"] == "error"
    assert result["error_type"] == "storage_error"
    assert result["retry_suggested"] is True


@pytest.mark.anyio
@pytest.mark.parametrize("bad_name", [None, 42, True, []])
async def test_delete_template_non_string_name(templates_dir, bad_name):
    result = await slop_studio.templates.delete_template(bad_name)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False


@pytest.mark.anyio
async def test_delete_template_workflow_file_error_still_succeeds(templates_dir, monkeypatch):
    # Partial failure: meta unlinks fine but workflow file raises OSError.
    # Template is gone (meta is canonical marker) so success is the correct response.
    from pathlib import Path

    _write_meta(templates_dir, "partial_del")
    (templates_dir / "partial_del.json").write_text(json.dumps(SAMPLE_WORKFLOW))

    original_unlink = Path.unlink

    def failing_unlink(self, *args, **kwargs):
        if self.name == "partial_del.json":
            raise OSError("permission denied")
        return original_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", failing_unlink)

    result = await slop_studio.templates.delete_template("partial_del")

    assert result["status"] == "success"
    assert not (templates_dir / "partial_del.meta.json").exists()


@pytest.mark.parametrize("name, meta_path, workflow_path", list(_starter_template_pairs()))
def test_starter_template_3d_outputs_are_retrievable(name, meta_path, workflow_path):
    """A starter declaring ``output_keys: ["3d"]`` must actually save a mesh.

    ``get_image`` scans ComfyUI's history for known output collection keys and
    prefers ``images``, so a 3D template needs (a) a ``SaveGLB`` node — whose UI
    payload is the ``3d`` key with ``{filename, subfolder}`` entries the
    retrieval path understands, unlike ``Save3DAdvanced``'s bare path list —
    and (b) no image-saving node that would shadow the mesh.
    """
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("output_keys") != ["3d"]:
        pytest.skip(f"{name} is not a 3D template")

    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
    class_types = [node.get("class_type") for node in workflow.values()]

    assert class_types.count("SaveGLB") == 1, f"{name}: expected exactly one SaveGLB output node"
    for shadowing in ("SaveImage", "PreviewImage", "SaveAudio", "Save3DAdvanced"):
        assert shadowing not in class_types, (
            f"{name}: {shadowing} would shadow the mesh — get_image prefers image outputs"
        )


# ── enum input validation ──


def _enum_meta(**option_overrides):
    """Sample meta whose 'style' input is an enum over the sample workflow."""
    style = {
        "node_id": "6",
        "field": "text",
        "type": "optional",
        "input_type": "enum",
        "description": "Style",
        "prompt_input": "prompt",
        "options": {
            "none": {},
            "inky": {
                "value": "inky.safetensors",
                "prompt_suffix": "ink wash style",
                "patches": [{"node_id": "47", "field": "width", "value": 512}],
            },
        },
        **option_overrides,
    }
    return _sample_meta(
        inputs={
            "prompt": {"node_id": "6", "field": "text", "type": "required", "description": "Prompt"},
            "style": style,
        }
    )


@pytest.mark.anyio
async def test_add_template_accepts_valid_enum_input(templates_dir):
    result = await slop_studio.templates.add_template("ok_enum", SAMPLE_WORKFLOW, _enum_meta())

    assert result["status"] == "success"
    on_disk = json.loads((templates_dir / "ok_enum.meta.json").read_text())
    assert on_disk["inputs"]["style"]["options"]["inky"]["prompt_suffix"] == "ink wash style"


@pytest.mark.anyio
@pytest.mark.parametrize("options", [{}, "inky", None])
async def test_add_template_rejects_enum_without_options(templates_dir, options):
    meta = _enum_meta(options=options)

    result = await slop_studio.templates.add_template("bad_enum_opts", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "non-empty 'options'" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_enum_option_that_is_not_an_object(templates_dir):
    meta = _enum_meta(options={"inky": "inky.safetensors"})

    result = await slop_studio.templates.add_template("bad_enum_opt", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert "must be a JSON object" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_enum_patch_missing_field(templates_dir):
    meta = _enum_meta(options={"inky": {"patches": [{"node_id": "47", "value": 512}]}})

    result = await slop_studio.templates.add_template("bad_enum_patch", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert "missing required 'field'" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_enum_patch_missing_value(templates_dir):
    """A patch without a 'value' is silently a no-op at runtime — reject it here."""
    meta = _enum_meta(options={"inky": {"patches": [{"node_id": "47", "field": "width"}]}})

    result = await slop_studio.templates.add_template("bad_enum_patch_val", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert "missing required 'value'" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_enum_default_not_in_options(templates_dir):
    meta = _enum_meta(default="sketchy")

    result = await slop_studio.templates.add_template("bad_enum_default", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert "is not one of its options" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_enum_prompt_input_naming_unknown_input(templates_dir):
    meta = _enum_meta(prompt_input="caption")

    result = await slop_studio.templates.add_template("bad_enum_prompt", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert "does not name another input" in result["error"]


@pytest.mark.anyio
async def test_add_template_rejects_enum_empty_prompt_suffix(templates_dir):
    meta = _enum_meta(options={"inky": {"prompt_suffix": ""}})

    result = await slop_studio.templates.add_template("bad_enum_suffix", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert "prompt_suffix" in result["error"]


@pytest.mark.anyio
@pytest.mark.parametrize("text_field", ["prompt_prefix", "prompt_suffix"])
async def test_add_template_rejects_prompt_text_without_prompt_input(templates_dir, text_field):
    """Prompt text has nowhere to go without prompt_input, and resolution skips
    it silently — the template would be accepted but not behave as written."""
    meta = _enum_meta(options={"inky": {text_field: "ink wash style"}})
    del meta["inputs"]["style"]["prompt_input"]

    result = await slop_studio.templates.add_template("bad_enum_no_target", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "must also declare 'prompt_input'" in result["error"]


@pytest.mark.anyio
async def test_add_template_accepts_enum_without_prompt_input_when_no_prompt_text(templates_dir):
    """The resolution enum sets a value and nothing else — no prompt_input needed."""
    meta = _enum_meta(options={"1k": {"value": 1.0}, "2k": {"value": 2.0}})
    del meta["inputs"]["style"]["prompt_input"]

    result = await slop_studio.templates.add_template("ok_enum_no_target", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"


# ── number input validation ──


def _number_meta(**overrides):
    """Sample meta whose 't' input is a number on the sample workflow."""
    t = {
        "node_id": "6",
        "field": "text",
        "type": "optional",
        "input_type": "number",
        "minimum": 0,
        "maximum": 1,
        "decimals": 2,
        "default": 0.5,
        "as_string": True,
        "description": "Mix weight",
        **overrides,
    }
    return _sample_meta(inputs={"t": t})


@pytest.mark.anyio
async def test_add_template_accepts_valid_number_input(templates_dir):
    result = await slop_studio.templates.add_template("ok_number", SAMPLE_WORKFLOW, _number_meta())

    assert result["status"] == "success"
    on_disk = json.loads((templates_dir / "ok_number.meta.json").read_text())
    assert on_disk["inputs"]["t"]["input_type"] == "number"


@pytest.mark.anyio
async def test_add_template_accepts_number_input_with_only_bounds(templates_dir):
    meta = _number_meta()
    for key in ("decimals", "default", "as_string"):
        del meta["inputs"]["t"][key]

    result = await slop_studio.templates.add_template("ok_number_bare", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "success"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "overrides, removed, expected",
    [
        ({}, "minimum", "'minimum'"),
        ({}, "maximum", "'maximum'"),
        ({"minimum": "0"}, None, "'minimum'"),
        ({"maximum": True}, None, "'maximum'"),
        ({"maximum": float("inf")}, None, "'maximum'"),
        ({"minimum": 2}, None, "must not exceed 'maximum'"),
        ({"decimals": True}, None, "'decimals'"),
        ({"decimals": -1}, None, "'decimals'"),
        ({"decimals": 1.5}, None, "'decimals'"),
        ({"as_string": "yes"}, None, "'as_string'"),
        ({"default": 1.5}, None, "default"),
        ({"default": 0.333}, None, "default"),
        ({"default": "0.25, 0.75"}, None, "default"),
        ({"default": True}, None, "default"),
    ],
)
async def test_add_template_rejects_bad_number_input(templates_dir, overrides, removed, expected):
    meta = _number_meta(**overrides)
    t = meta["inputs"]["t"]
    if removed:
        del t[removed]

    result = await slop_studio.templates.add_template("bad_number", SAMPLE_WORKFLOW, meta)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False
    assert "Number input 't'" in result["error"]
    assert expected in result["error"]
    assert not (templates_dir / "bad_number.meta.json").exists()


@pytest.mark.anyio
async def test_update_template_rejects_bad_number_input(templates_dir):
    await slop_studio.templates.add_template("upd_number", SAMPLE_WORKFLOW, _sample_meta())

    result = await slop_studio.templates.update_template("upd_number", metadata=_number_meta(maximum=-1))

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "Number input 't'" in result["error"]


@pytest.mark.parametrize(
    "value, expected",
    [(0, "0"), (1, "1"), (0.37, "0.37"), ("0.37", "0.37"), (0.5, "0.5"), (" 0.50 ", "0.5"), ("-0", "0"), (".5", "0.5")],
)
def test_parse_number_input_accepts_one_plain_number(value, expected):
    from slop_studio.templates import number_input_value, parse_number_input

    defn = _number_meta()["inputs"]["t"]
    assert number_input_value(parse_number_input("t", value, defn), defn) == expected


@pytest.mark.parametrize(
    "value",
    [
        1.5,
        -0.1,
        0.333,
        "0.333",
        "0.25, 0.75",
        "0.25 0.75",
        "abc",
        "",
        True,
        [0.5],
        None,
        float("nan"),
        "nan",
        "inf",
        "1e-1",
        chr(0x0660) + ".5",  # ARABIC-INDIC DIGIT ZERO, which a bare \d would match
    ],
)
def test_parse_number_input_refuses_out_of_kind(value):
    from slop_studio.templates import parse_number_input

    with pytest.raises(ValueError) as exc:
        parse_number_input("t", value, _number_meta()["inputs"]["t"])

    assert str(exc.value).startswith("Input 't' must be a number from 0 to 1 with at most 2 decimal places, got ")


def test_number_input_value_without_as_string_is_int_or_float():
    from slop_studio.templates import number_input_value, parse_number_input

    defn = {"minimum": 0, "maximum": 100}
    assert number_input_value(parse_number_input("n", "40", defn), defn) == 40
    assert isinstance(number_input_value(parse_number_input("n", 40.0, defn), defn), int)
    assert number_input_value(parse_number_input("n", "2.5", defn), defn) == 2.5


_BFL_HF_PREFIX = "https://huggingface.co/black-forest-labs/"


def _starter_bfl_hf_urls():
    """Map each (repo_id, revision) to {path: [declaring template, ...]} for every
    black-forest-labs Hugging Face ``resolve`` URL a shipped starter declares."""
    from pathlib import Path

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    repos = {}
    for meta_path in sorted(starter_dir.glob("*.meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        for req in meta.get("model_requirements") or []:
            url = req.get("url", "")
            if not url.startswith(_BFL_HF_PREFIX):
                continue
            org, repo, kind, revision, path = url.removeprefix("https://huggingface.co/").split("/", 4)
            assert kind == "resolve", f"{meta_path.name}: expected a /resolve/ URL, got {url}"
            files = repos.setdefault((f"{org}/{repo}", revision), {})
            files.setdefault(path, []).append(meta_path.name.removesuffix(".meta.json"))
    return repos


@pytest.mark.skipif(not os.environ.get("HF_TOKEN"), reason="needs HF_TOKEN for the gated black-forest-labs repos")
def test_starter_bfl_huggingface_urls_name_existing_files():
    """Network check: every black-forest-labs Hugging Face URL a starter template
    declares must name a file that exists in that repo. A typo'd filename only
    surfaces as a 404 at download time, so list each repo's tree and compare."""
    import httpx

    repos = _starter_bfl_hf_urls()
    assert repos, "expected at least one starter to declare a black-forest-labs Hugging Face URL"

    headers = {"Authorization": f"Bearer {os.environ['HF_TOKEN']}"}
    missing = []
    for (repo_id, revision), files in repos.items():
        existing = set()
        url = f"https://huggingface.co/api/models/{repo_id}/tree/{revision}?recursive=true"
        while url:  # the tree API pages large listings through a Link: rel="next" header
            response = httpx.get(url, headers=headers, timeout=30.0)
            response.raise_for_status()
            existing.update(entry["path"] for entry in response.json() if entry.get("type") == "file")
            url = response.links.get("next", {}).get("url")
        for path, templates in files.items():
            if path not in existing:
                missing.append(f"{repo_id}@{revision}/{path} (declared by {', '.join(templates)})")

    assert not missing, "starter templates point at files missing from Hugging Face:\n" + "\n".join(missing)
