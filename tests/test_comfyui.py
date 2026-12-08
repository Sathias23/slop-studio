import base64
import importlib
import io
import json
import os

import httpx
import pytest
import respx

import slop_studio.comfyui
import slop_studio.config

SAMPLE_WORKFLOW = {
    "3": {
        "class_type": "KSampler",
        "inputs": {
            "seed": 0,
            "steps": 4,
            "cfg": 1.0,
            "model": ["4", 0],
            "positive": ["6", 0],
            "negative": ["7", 0],
            "sampler_name": "euler",
            "scheduler": "simple",
            "latent_image": ["5", 0],
            "denoise": 1.0,
        },
    },
    "5": {
        "class_type": "EmptyLatentImage",
        "inputs": {"width": 1024, "height": 1024, "batch_size": 1},
    },
    "6": {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": "", "clip": ["4", 1]},
    },
}

SAMPLE_META = {
    "name": "test_template",
    "model": "test-model",
    "description": "Test template",
    "expected_duration": "5 seconds",
    "inputs": {
        "prompt": {
            "node_id": "6",
            "field": "text",
            "type": "required",
            "description": "Prompt text",
        }
    },
    "aspect_ratios": {
        "1:1": {"width": 1024, "height": 1024},
        "16:9": {"width": 1344, "height": 768},
    },
    "resolution_nodes": [{"node_id": "5", "width_field": "width", "height_field": "height"}],
}


def write_template(templates_dir, name, workflow, meta):
    """Helper to write template files to the test directory."""
    (templates_dir / f"{name}.json").write_text(json.dumps(workflow), encoding="utf-8")
    (templates_dir / f"{name}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


@pytest.fixture
def templates_dir(tmp_path, monkeypatch):
    """Set up a temporary templates directory with test fixtures."""
    monkeypatch.setenv("SLOP_STUDIO_TEMPLATES_DIR", str(tmp_path))
    monkeypatch.setenv("COMFYUI_URL", "http://test-comfyui:8188")
    importlib.reload(slop_studio.config)
    importlib.reload(slop_studio.comfyui)
    return tmp_path


@pytest.fixture
def sample_templates(templates_dir):
    """Write sample template files and return the templates dir."""
    write_template(templates_dir, "test_template", SAMPLE_WORKFLOW, SAMPLE_META)
    return templates_dir


COMFYUI_URL = "http://test-comfyui:8188"


@pytest.mark.anyio
@respx.mock
async def test_queue_prompt_success(sample_templates):
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    result = await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})
    # Exact response shape: the two export fields and nothing else — the full
    # submitted graph is deliberately kept out of every submission response.
    assert set(result) == {"status", "prompt_id", "effective_seeds", "submitted_workflow_sha256"}
    assert result["status"] == "success"
    assert result["prompt_id"] == "abc-123"


@pytest.mark.anyio
@respx.mock
async def test_input_injection(sample_templates):
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})

    request_body = json.loads(respx.calls.last.request.content)
    assert request_body["prompt"]["6"]["inputs"]["text"] == "hello"


@pytest.mark.anyio
@respx.mock
async def test_seed_randomization(sample_templates, monkeypatch):
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    # Mock random.randint to return a known value
    monkeypatch.setattr(slop_studio.comfyui.random, "randint", lambda a, b: 42)
    await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})

    request_body = json.loads(respx.calls.last.request.content)
    assert request_body["prompt"]["3"]["inputs"]["seed"] == 42


@pytest.mark.anyio
@respx.mock
async def test_aspect_ratio_injection(sample_templates):
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"}, aspect_ratio="16:9")

    request_body = json.loads(respx.calls.last.request.content)
    assert request_body["prompt"]["5"]["inputs"]["width"] == 1344
    assert request_body["prompt"]["5"]["inputs"]["height"] == 768


# ── partner-API auth forwarding (extra_data.api_key_comfy_org) ──

PARTNER_WORKFLOW = {
    "268": {
        "class_type": "OpenAIGPTImage1",
        "inputs": {
            "prompt": "",
            "seed": 0,
            "quality": "low",
            "size": "1024x1024",
            "model": "gpt-image-2",
        },
    },
    "269": {
        "class_type": "SaveImage",
        "inputs": {"filename_prefix": "out", "images": ["268", 0]},
    },
}

PARTNER_META = {
    "name": "partner_template",
    "model": "gpt-image-2",
    "description": "Partner-API test template",
    "expected_duration": "5 seconds",
    "inputs": {
        "prompt": {"node_id": "268", "field": "prompt", "type": "required", "description": "Prompt"},
    },
    "aspect_ratios": {"1:1": {"size": "1024x1024"}},
    "resolution_nodes": [{"node_id": "268", "field_map": {"size": "size"}}],
}


@pytest.mark.anyio
@respx.mock
async def test_non_partner_workflow_omits_extra_data_when_no_key(sample_templates, monkeypatch):
    """Plain KSampler workflow must not grow an extra_data block regardless of
    whether a key is configured — keeps the non-partner error surface minimal."""
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "")
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})

    request_body = json.loads(respx.calls.last.request.content)
    assert "extra_data" not in request_body


@pytest.mark.anyio
@respx.mock
async def test_non_partner_workflow_omits_extra_data_even_with_key(sample_templates, monkeypatch):
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "comfyui-TESTKEY")
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})

    request_body = json.loads(respx.calls.last.request.content)
    assert "extra_data" not in request_body


@pytest.mark.anyio
@respx.mock
async def test_partner_workflow_attaches_api_key(templates_dir, monkeypatch):
    """A workflow containing OpenAIGPTImage1 must carry extra_data.api_key_comfy_org."""
    write_template(templates_dir, "partner_template", PARTNER_WORKFLOW, PARTNER_META)
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "comfyui-TESTKEY")
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )

    result = await slop_studio.comfyui.queue_prompt("partner_template", {"prompt": "hello"})

    assert set(result) == {"status", "prompt_id", "effective_seeds", "submitted_workflow_sha256"}
    assert result["status"] == "success"
    assert result["prompt_id"] == "abc-123"
    request_body = json.loads(respx.calls.last.request.content)
    assert request_body.get("extra_data") == {"api_key_comfy_org": "comfyui-TESTKEY"}


@pytest.mark.anyio
@respx.mock
async def test_partner_workflow_fails_fast_without_key(templates_dir, monkeypatch):
    """Partner template + missing key must return auth_failed BEFORE hitting /prompt."""
    write_template(templates_dir, "partner_template", PARTNER_WORKFLOW, PARTNER_META)
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "")
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )

    result = await slop_studio.comfyui.queue_prompt("partner_template", {"prompt": "hello"})

    assert result["status"] == "error"
    assert result["error_type"] == "auth_failed"
    assert result["backend"] == "local"
    assert "OpenAIGPTImage1" in result["error"]
    assert "slop-studio auth --comfy-cloud" in result["error"]

    # No POST should have been made
    assert len(respx.calls) == 0


@pytest.mark.anyio
@respx.mock
async def test_gpt_image_2_5_starter_submits_dotted_fields_with_api_key(templates_dir, monkeypatch):
    """The shipped GPT Image 2.5 template goes out with the partner key and
    its dynamic-combo settings written to the node's dotted `model.*` keys."""
    from pathlib import Path

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    name = "api_openai_gpt_image_2_5_t2i"
    workflow = json.loads((starter_dir / f"{name}.json").read_text(encoding="utf-8"))
    meta = json.loads((starter_dir / f"{name}.meta.json").read_text(encoding="utf-8"))
    write_template(templates_dir, name, workflow, meta)
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "comfyui-TESTKEY")
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )

    result = await slop_studio.comfyui.queue_prompt(
        name,
        {"prompt": "a lighthouse", "model": "sunburst", "quality": "max", "background": "transparent"},
        aspect_ratio="16:9",
    )

    assert result["status"] == "success"
    request_body = json.loads(respx.calls.last.request.content)
    assert request_body["extra_data"] == {"api_key_comfy_org": "comfyui-TESTKEY"}
    node = request_body["prompt"]["271"]
    assert node["class_type"] == "OpenAIGPTImageNodeV2"
    assert node["inputs"]["prompt"] == "a lighthouse"
    assert node["inputs"]["model"] == "gpt-image-2.5-sunburst"
    assert node["inputs"]["model.quality"] == "max"
    assert node["inputs"]["model.background"] == "transparent"
    assert node["inputs"]["model.size"] == "Custom"
    assert (node["inputs"]["model.custom_width"], node["inputs"]["model.custom_height"]) == (1536, 864)


@pytest.mark.anyio
@respx.mock
async def test_nano_banana_3_starter_submits_nested_aspect_ratio_with_api_key(templates_dir, monkeypatch, tmp_path):
    """The shipped Nano Banana 3 edit template goes out with the partner key,
    the aspect ratio in the resolution combo's dotted key and the enum values
    the node expects."""
    from pathlib import Path

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    name = "api_nano_banana_3_edit_1img"
    workflow = json.loads((starter_dir / f"{name}.json").read_text(encoding="utf-8"))
    meta = json.loads((starter_dir / f"{name}.meta.json").read_text(encoding="utf-8"))
    write_template(templates_dir, name, workflow, meta)
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "comfyui-TESTKEY")
    respx.post(f"{COMFYUI_URL}/upload/image").mock(return_value=httpx.Response(200, json={"name": "uploaded.png"}))
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    reference = tmp_path / "ref.png"
    from PIL import Image as _PILImage

    _PILImage.new("RGB", (8, 8), "red").save(reference)

    result = await slop_studio.comfyui.queue_prompt(
        name,
        {
            "prompt": "add a storm",
            "image1": str(reference),
            "resolution": "4K",
            "background": "transparent",
            "thinking": "high",
        },
        aspect_ratio="8:1",
    )

    assert result["status"] == "success"
    request_body = json.loads(respx.calls.last.request.content)
    assert request_body["extra_data"] == {"api_key_comfy_org": "comfyui-TESTKEY"}
    node = request_body["prompt"]["1"]
    assert node["class_type"] == "GeminiNanoBanana3"
    assert node["inputs"]["prompt"] == "add a storm"
    assert node["inputs"]["resolution"] == "4K"
    assert node["inputs"]["resolution.aspect_ratio"] == "8:1"
    assert node["inputs"]["background"] == "transparent"
    assert node["inputs"]["thinking_level"] == "HIGH"
    assert node["inputs"]["images.image_1"] == ["11", 0]
    assert request_body["prompt"]["11"]["inputs"]["image"] == "uploaded.png"


@pytest.mark.parametrize(
    "class_type",
    [
        "OpenAIGPTImage1",
        "OpenAIGPTImageNodeV2",
        "Flux2ProImageNode",
        "Flux3ImageNode",
        "GeminiImage2Node",
        "GeminiNanoBanana3",
    ],
)
def test_workflow_partner_nodes_detects_known_classes(class_type):
    from slop_studio.backends.local import _workflow_partner_nodes

    workflow = {"1": {"class_type": class_type, "inputs": {}}}
    assert _workflow_partner_nodes(workflow) == [class_type]


def test_workflow_partner_nodes_empty_for_core_classes():
    from slop_studio.backends.local import _workflow_partner_nodes

    workflow = {
        "1": {"class_type": "KSampler", "inputs": {}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {}},
        "3": {"class_type": "SaveImage", "inputs": {}},
    }
    assert _workflow_partner_nodes(workflow) == []


def test_workflow_partner_nodes_returns_sorted_unique():
    from slop_studio.backends.local import _workflow_partner_nodes

    workflow = {
        "1": {"class_type": "GeminiImage2Node", "inputs": {}},
        "2": {"class_type": "KSampler", "inputs": {}},
        "3": {"class_type": "OpenAIGPTImage1", "inputs": {}},
        "4": {"class_type": "OpenAIGPTImage1", "inputs": {}},
    }
    assert _workflow_partner_nodes(workflow) == ["GeminiImage2Node", "OpenAIGPTImage1"]


@pytest.mark.parametrize(
    "bad_node",
    [
        None,
        "string",
        42,
        [],
        {"inputs": {}},  # missing class_type
        {"class_type": None, "inputs": {}},
        {"class_type": 42, "inputs": {}},
        {"class_type": [], "inputs": {}},
    ],
)
def test_workflow_partner_nodes_ignores_malformed_entries(bad_node):
    """Defensive guards: hand-edited templates with malformed node entries
    must not crash detection — they just don't match."""
    from slop_studio.backends.local import _workflow_partner_nodes

    workflow = {"1": bad_node, "2": {"class_type": "OpenAIGPTImage1", "inputs": {}}}
    assert _workflow_partner_nodes(workflow) == ["OpenAIGPTImage1"]


MIXED_PARTNER_WORKFLOW = {
    "10": {
        "class_type": "OpenAIGPTImage1",
        "inputs": {"prompt": "", "seed": 0, "size": "1024x1024", "model": "gpt-image-2"},
    },
    "20": {
        "class_type": "GeminiImage2Node",
        "inputs": {"prompt": "", "seed": 0, "aspect_ratio": "1:1"},
    },
    "30": {
        "class_type": "SaveImage",
        "inputs": {"filename_prefix": "out", "images": ["10", 0]},
    },
}


@pytest.mark.anyio
@respx.mock
async def test_multi_partner_workflow_error_lists_all_classes(templates_dir, monkeypatch):
    """Error message must enumerate every partner class found, alphabetically
    sorted, with both the friendly label and the raw class_type."""
    meta = {**PARTNER_META, "name": "multi_partner"}
    meta["inputs"] = {"prompt": {"node_id": "10", "field": "prompt", "type": "required", "description": "Prompt"}}
    meta["resolution_nodes"] = [{"node_id": "10", "field_map": {"size": "size"}}]
    write_template(templates_dir, "multi_partner", MIXED_PARTNER_WORKFLOW, meta)
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "")

    result = await slop_studio.comfyui.queue_prompt("multi_partner", {"prompt": "hello"})

    assert result["error_type"] == "auth_failed"
    # Both classes appear, sorted (Gemini before OpenAI)
    assert result["error"].index("GeminiImage2Node") < result["error"].index("OpenAIGPTImage1")
    assert "Google Gemini Image (Nano Banana)" in result["error"]
    assert "OpenAI GPT Image" in result["error"]


@pytest.mark.anyio
@respx.mock
async def test_multi_partner_workflow_attaches_single_extra_data(templates_dir, monkeypatch):
    """Multiple partner classes in one workflow produce exactly one extra_data
    block with the single shared api_key_comfy_org field — not a list, not per-node."""
    meta = {**PARTNER_META, "name": "multi_partner"}
    meta["inputs"] = {"prompt": {"node_id": "10", "field": "prompt", "type": "required", "description": "Prompt"}}
    meta["resolution_nodes"] = [{"node_id": "10", "field_map": {"size": "size"}}]
    write_template(templates_dir, "multi_partner", MIXED_PARTNER_WORKFLOW, meta)
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "comfyui-TESTKEY")
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )

    result = await slop_studio.comfyui.queue_prompt("multi_partner", {"prompt": "hello"})

    assert set(result) == {"status", "prompt_id", "effective_seeds", "submitted_workflow_sha256"}
    assert result["status"] == "success"
    assert result["prompt_id"] == "abc-123"
    request_body = json.loads(respx.calls.last.request.content)
    assert request_body["extra_data"] == {"api_key_comfy_org": "comfyui-TESTKEY"}


PARTNER_WITH_IMAGE_WORKFLOW = {
    "268": {
        "class_type": "OpenAIGPTImage1",
        "inputs": {"prompt": "", "seed": 0, "size": "1024x1024", "model": "gpt-image-2", "image": ["271", 0]},
    },
    "271": {"class_type": "LoadImage", "inputs": {"image": "placeholder.png"}},
    "269": {"class_type": "SaveImage", "inputs": {"filename_prefix": "out", "images": ["268", 0]}},
}

PARTNER_WITH_IMAGE_META = {
    "name": "partner_image",
    "model": "gpt-image-2",
    "description": "Partner-API test template with image input",
    "expected_duration": "5 seconds",
    "inputs": {
        "prompt": {"node_id": "268", "field": "prompt", "type": "required", "description": "Prompt"},
        "image1": {"node_id": "271", "field": "image", "type": "required", "input_type": "image", "description": "Ref"},
    },
    "aspect_ratios": {"1:1": {"size": "1024x1024"}},
    "resolution_nodes": [{"node_id": "268", "field_map": {"size": "size"}}],
}


@pytest.mark.anyio
@respx.mock
async def test_partner_fail_fast_skips_image_upload(templates_dir, monkeypatch, tmp_path):
    """When a partner template needs an image but the key is missing, fail-fast
    must trigger BEFORE _inject_inputs uploads — otherwise users wait for a
    multi-MB upload only to see an auth error they could've gotten instantly."""
    write_template(templates_dir, "partner_image", PARTNER_WITH_IMAGE_WORKFLOW, PARTNER_WITH_IMAGE_META)
    monkeypatch.setattr("slop_studio.backends.local.get_comfy_cloud_api_key", lambda: "")

    # Mock both endpoints; assert neither is hit
    upload_route = respx.post(f"{COMFYUI_URL}/upload/image").mock(
        return_value=httpx.Response(200, json={"name": "uploaded.png"})
    )
    prompt_route = respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )

    # Use a real-looking path; _upload_image would try to open it if reached
    fake_image = tmp_path / "ref.png"
    from PIL import Image as _PILImage

    _PILImage.new("RGB", (8, 8), "red").save(fake_image)

    result = await slop_studio.comfyui.queue_prompt("partner_image", {"prompt": "hello", "image1": str(fake_image)})

    assert result["error_type"] == "auth_failed"
    assert not upload_route.called, "upload should not run when partner auth fails fast"
    assert not prompt_route.called, "prompt POST should not run when partner auth fails fast"


@pytest.mark.anyio
@respx.mock
async def test_default_resolution_when_no_aspect_ratio(sample_templates):
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})

    request_body = json.loads(respx.calls.last.request.content)
    assert request_body["prompt"]["5"]["inputs"]["width"] == 1024
    assert request_body["prompt"]["5"]["inputs"]["height"] == 1024


@pytest.mark.anyio
@respx.mock
async def test_unreachable_comfyui_returns_transient_error(sample_templates):
    respx.post(f"{COMFYUI_URL}/prompt").mock(side_effect=httpx.ConnectError("Connection refused"))
    result = await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})
    assert result["status"] == "error"
    assert result["error_type"] == "unreachable"
    assert result["retry_suggested"] is True


@pytest.mark.anyio
async def test_missing_template_returns_terminal_error(templates_dir):
    result = await slop_studio.comfyui.queue_prompt("nonexistent", {"prompt": "hello"})
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False
    assert "not found" in result["error"]


@pytest.mark.anyio
async def test_invalid_aspect_ratio_returns_terminal_error(sample_templates):
    result = await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"}, aspect_ratio="21:9")
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False
    assert "21:9" in result["error"]


@pytest.mark.anyio
async def test_missing_required_input_returns_terminal_error(sample_templates):
    result = await slop_studio.comfyui.queue_prompt("test_template", {})
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False
    assert "prompt" in result["error"]


@pytest.mark.anyio
@respx.mock
async def test_comfyui_400_returns_terminal_error(sample_templates):
    respx.post(f"{COMFYUI_URL}/prompt").mock(return_value=httpx.Response(400, text="Invalid workflow"))
    result = await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_workflow"
    assert result["retry_suggested"] is False


@pytest.mark.anyio
@respx.mock
async def test_comfyui_503_returns_transient_error(sample_templates):
    respx.post(f"{COMFYUI_URL}/prompt").mock(return_value=httpx.Response(503, text="Service Unavailable"))
    result = await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})
    assert result["status"] == "error"
    assert result["error_type"] == "unreachable"
    assert result["retry_suggested"] is True


# -- check_job test fixtures --

HISTORY_COMPLETED = {
    "abc-123": {
        "outputs": {"9": {"images": [{"filename": "ComfyUI_00042_.png", "subfolder": "", "type": "output"}]}},
        "status": {"status_str": "success", "completed": True, "messages": []},
    }
}

HISTORY_FAILED = {
    "abc-123": {
        "outputs": {},
        "status": {
            "status_str": "error",
            "completed": True,
            "messages": [["execution_error", {"message": "Node type 'KSamplerAdvanced_v2' not found", "node_id": "3"}]],
        },
    }
}

HISTORY_RUNNING = {
    "abc-123": {
        "outputs": {},
        "status": {"status_str": "", "completed": False, "messages": []},
    }
}

HISTORY_PENDING = {}


@pytest.mark.anyio
@respx.mock
async def test_check_job_single_check_completed(templates_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_COMPLETED))
    result = await slop_studio.comfyui.check_job("abc-123")
    assert result["status"] == "completed"
    assert result["prompt_id"] == "abc-123"
    assert "9" in result["outputs"]


@pytest.mark.anyio
@respx.mock
async def test_check_job_single_check_pending(templates_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_PENDING))
    result = await slop_studio.comfyui.check_job("abc-123")
    assert result == {"status": "pending", "prompt_id": "abc-123"}


@pytest.mark.anyio
@respx.mock
async def test_check_job_single_check_running(templates_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_RUNNING))
    result = await slop_studio.comfyui.check_job("abc-123")
    assert result == {"status": "running", "prompt_id": "abc-123"}


@pytest.mark.anyio
@respx.mock
async def test_check_job_polling_returns_completed(templates_dir, monkeypatch):
    sleep_calls = []

    async def mock_sleep(seconds):
        sleep_calls.append(seconds)

    monkeypatch.setattr(slop_studio.comfyui.asyncio, "sleep", mock_sleep)

    route = respx.get(f"{COMFYUI_URL}/history/abc-123")
    route.side_effect = [
        httpx.Response(200, json=HISTORY_RUNNING),
        httpx.Response(200, json=HISTORY_COMPLETED),
    ]
    result = await slop_studio.comfyui.check_job("abc-123", wait=30)
    assert result["status"] == "completed"
    assert result["prompt_id"] == "abc-123"
    assert len(sleep_calls) == 1


@pytest.mark.anyio
@respx.mock
async def test_check_job_early_return_on_completion(templates_dir, monkeypatch):
    sleep_calls = []

    async def mock_sleep(seconds):
        sleep_calls.append(seconds)

    monkeypatch.setattr(slop_studio.comfyui.asyncio, "sleep", mock_sleep)

    route = respx.get(f"{COMFYUI_URL}/history/abc-123")
    route.side_effect = [
        httpx.Response(200, json=HISTORY_RUNNING),
        httpx.Response(200, json=HISTORY_COMPLETED),
    ]
    result = await slop_studio.comfyui.check_job("abc-123", wait=30)
    assert result["status"] == "completed"
    # Only one sleep call — returned early after first poll
    assert len(sleep_calls) == 1
    assert sleep_calls[0] == 3


@pytest.mark.anyio
@respx.mock
async def test_check_job_poll_timeout_returns_running(templates_dir, monkeypatch):
    async def mock_sleep(seconds):
        pass

    monkeypatch.setattr(slop_studio.comfyui.asyncio, "sleep", mock_sleep)

    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_RUNNING))
    result = await slop_studio.comfyui.check_job("abc-123", wait=10)
    assert result == {"status": "running", "prompt_id": "abc-123"}


@pytest.mark.anyio
@respx.mock
async def test_check_job_failed_returns_error(templates_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_FAILED))
    result = await slop_studio.comfyui.check_job("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "generation_failed"
    assert result["retry_suggested"] is False


@pytest.mark.anyio
@respx.mock
async def test_check_job_unreachable_returns_transient_error(templates_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(side_effect=httpx.ConnectError("Connection refused"))
    result = await slop_studio.comfyui.check_job("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "unreachable"
    assert result["retry_suggested"] is True


@pytest.mark.anyio
@respx.mock
async def test_check_job_poll_interval_is_3_seconds(templates_dir, monkeypatch):
    sleep_calls = []

    async def mock_sleep(seconds):
        sleep_calls.append(seconds)

    monkeypatch.setattr(slop_studio.comfyui.asyncio, "sleep", mock_sleep)

    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_RUNNING))
    await slop_studio.comfyui.check_job("abc-123", wait=10)
    assert all(s == 3 for s in sleep_calls)
    assert len(sleep_calls) > 0


@pytest.mark.anyio
@respx.mock
async def test_check_job_wait_capped_at_45(templates_dir, monkeypatch):
    sleep_calls = []

    async def mock_sleep(seconds):
        sleep_calls.append(seconds)

    monkeypatch.setattr(slop_studio.comfyui.asyncio, "sleep", mock_sleep)

    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_RUNNING))
    await slop_studio.comfyui.check_job("abc-123", wait=120)
    total_elapsed = sum(sleep_calls)
    assert total_elapsed <= 45
    # 45s / 3s = 15 max iterations
    assert len(sleep_calls) <= 15


@pytest.mark.anyio
async def test_mcp_check_job_not_registered():
    """check_job is deprecated — verify it is no longer exposed as a tool."""
    import slop_studio.comfyui as _comfyui
    import slop_studio.config as _config
    import slop_studio.server as _server

    importlib.reload(_config)
    importlib.reload(_comfyui)
    importlib.reload(_server)

    tools = await _server.mcp.list_tools()
    tool_names = [t.name for t in tools]
    assert "check_job" not in tool_names


@pytest.mark.anyio
async def test_mcp_queue_prompt_registered():
    import slop_studio.comfyui as _comfyui
    import slop_studio.config as _config
    import slop_studio.server as _server

    importlib.reload(_config)
    importlib.reload(_comfyui)
    importlib.reload(_server)

    tools = await _server.mcp.list_tools()
    tool_names = [t.name for t in tools]
    assert "queue_prompt" in tool_names


# -- get_image test fixtures --

HISTORY_COMPLETED_WITH_IMAGE = {
    "abc-123": {
        "outputs": {"9": {"images": [{"filename": "ComfyUI_00042_.png", "subfolder": "", "type": "output"}]}},
        "status": {"status_str": "success", "completed": True, "messages": []},
    }
}

HISTORY_COMPLETED_NO_OUTPUT = {
    "abc-123": {
        "outputs": {},
        "status": {"status_str": "success", "completed": True, "messages": []},
    }
}


def _make_fake_image_bytes(width=64, height=64, mode="RGB") -> bytes:
    """Create a minimal valid PNG image for testing."""
    import io as _io

    from PIL import Image as PILImage

    img = PILImage.new(mode, (width, height), color=(255, 0, 0))
    buf = _io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


FAKE_IMAGE_BYTES = _make_fake_image_bytes()


@pytest.fixture
def output_dir(tmp_path, monkeypatch):
    """Override OUTPUT_DIR to use tmp_path for test isolation."""
    out = tmp_path / "output"
    out.mkdir()
    monkeypatch.setattr(slop_studio.comfyui, "OUTPUT_DIR", str(out))
    return out


@pytest.mark.anyio
@respx.mock
async def test_get_image_completed_returns_file_path(templates_dir, output_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert isinstance(result, dict)
    assert result["status"] == "success"
    assert result["prompt_id"] == "abc-123"
    assert os.path.isabs(result["file_path"])
    assert os.path.exists(result["file_path"])
    assert "thumbnail_base64" not in result


@pytest.mark.anyio
@respx.mock
async def test_get_image_saves_in_date_directory(templates_dir, output_dir):
    from datetime import date

    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    result = await slop_studio.comfyui.get_image("abc-123")
    today = date.today().isoformat()
    expected_path = output_dir / today / "ComfyUI_00042_.png"
    assert result["file_path"] == str(expected_path)


@pytest.mark.anyio
@respx.mock
async def test_get_image_creates_date_directory(templates_dir, output_dir):
    from datetime import date

    today = date.today().isoformat()
    date_dir = output_dir / today
    assert not date_dir.exists()

    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    await slop_studio.comfyui.get_image("abc-123")
    assert date_dir.exists()


@pytest.mark.anyio
@respx.mock
async def test_get_image_sanitizes_filename(templates_dir, output_dir):
    from datetime import date

    history_with_traversal = {
        "abc-123": {
            "outputs": {"9": {"images": [{"filename": "../../etc/passwd", "subfolder": "", "type": "output"}]}},
            "status": {"status_str": "success", "completed": True, "messages": []},
        }
    }
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=history_with_traversal))
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    result = await slop_studio.comfyui.get_image("abc-123")
    today = date.today().isoformat()
    expected_path = output_dir / today / "passwd"
    assert result["file_path"] == str(expected_path)
    assert os.path.exists(result["file_path"])


@pytest.mark.anyio
@respx.mock
async def test_get_image_pending_returns_error(templates_dir, output_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_PENDING))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False


@pytest.mark.anyio
@respx.mock
async def test_get_image_running_returns_error(templates_dir, output_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_RUNNING))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False


@pytest.mark.anyio
@respx.mock
async def test_get_image_completed_no_output_returns_error(templates_dir, output_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_COMPLETED_NO_OUTPUT))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "completed_no_output"
    assert result["retry_suggested"] is False


@pytest.mark.anyio
@respx.mock
async def test_get_image_storage_error(templates_dir, output_dir, monkeypatch):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    monkeypatch.setattr(os, "makedirs", lambda *a, **kw: (_ for _ in ()).throw(OSError("Permission denied")))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "storage_error"
    assert result["retry_suggested"] is True


@pytest.mark.anyio
@respx.mock
async def test_get_image_unreachable_returns_transient_error(templates_dir, output_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(side_effect=httpx.ConnectError("Connection refused"))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "unreachable"
    assert result["retry_suggested"] is True


@pytest.mark.anyio
async def test_mcp_get_image_registered():
    import slop_studio.comfyui as _comfyui
    import slop_studio.config as _config
    import slop_studio.server as _server

    importlib.reload(_config)
    importlib.reload(_comfyui)
    importlib.reload(_server)

    tools = await _server.mcp.list_tools()
    tool_names = [t.name for t in tools]
    assert "get_image" in tool_names


@pytest.mark.anyio
@respx.mock
async def test_get_image_view_http_error_returns_transient_error(templates_dir, output_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(404, text="Not Found"))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "unreachable"
    assert result["retry_suggested"] is True


@pytest.mark.anyio
@respx.mock
async def test_fetch_job_status_non_json_returns_failed(templates_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, text="not json"))
    result = await slop_studio.comfyui.check_job("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "generation_failed"


@pytest.mark.anyio
@respx.mock
async def test_get_image_dot_filename_returns_error(templates_dir, output_dir):
    history_dot = {
        "abc-123": {
            "outputs": {"9": {"images": [{"filename": ".", "subfolder": "", "type": "output"}]}},
            "status": {"status_str": "success", "completed": True, "messages": []},
        }
    }
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=history_dot))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "completed_no_output"


@pytest.mark.anyio
@respx.mock
async def test_get_image_passes_subfolder_to_view(templates_dir, output_dir):
    history_with_subfolder = {
        "abc-123": {
            "outputs": {
                "9": {"images": [{"filename": "ComfyUI_00042_.png", "subfolder": "subfolder_name", "type": "output"}]}
            },
            "status": {"status_str": "success", "completed": True, "messages": []},
        }
    }
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=history_with_subfolder))
    view_route = respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    await slop_studio.comfyui.get_image("abc-123")
    request = view_route.calls.last.request
    assert "subfolder=subfolder_name" in str(request.url)


# -- Hybrid image return tests (Story 2.2) --


@pytest.mark.anyio
@respx.mock
async def test_get_image_returns_dict_with_thumbnail(templates_dir, output_dir):
    """Verify result is a dict with status, file_path, prompt_id, and thumbnail_base64."""
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    result = await slop_studio.comfyui.get_image("abc-123", include_base64=True)
    assert isinstance(result, dict)
    assert result["status"] == "success"
    assert "file_path" in result
    assert "prompt_id" in result
    assert "thumbnail_base64" in result
    assert len(result["thumbnail_base64"]) > 0


@pytest.mark.anyio
@respx.mock
async def test_get_image_thumbnail_failure_omits_thumbnail(templates_dir, output_dir, monkeypatch):
    """When generate_thumbnail raises, result still has file_path but no thumbnail_base64."""
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    monkeypatch.setattr(
        slop_studio.comfyui, "generate_thumbnail", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    result = await slop_studio.comfyui.get_image("abc-123", include_base64=True)
    assert isinstance(result, dict)
    assert result["status"] == "success"
    assert os.path.exists(result["file_path"])
    assert "thumbnail_base64" not in result


@pytest.mark.anyio
@respx.mock
async def test_get_image_saves_full_res_before_thumbnail(templates_dir, output_dir, monkeypatch):
    """Verify the file is written to disk BEFORE generate_thumbnail is called."""
    from datetime import date
    from pathlib import Path

    call_order = []

    original_write_bytes = Path.write_bytes

    def tracking_write_bytes(self, data):
        if "ComfyUI" in str(self):
            call_order.append("file_write")
        return original_write_bytes(self, data)

    def tracking_thumbnail(*a, **kw):
        call_order.append("generate_thumbnail")
        raise RuntimeError("boom")

    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))
    monkeypatch.setattr(Path, "write_bytes", tracking_write_bytes)
    monkeypatch.setattr(slop_studio.comfyui, "generate_thumbnail", tracking_thumbnail)
    result = await slop_studio.comfyui.get_image("abc-123", include_base64=True)
    assert os.path.exists(result["file_path"])
    today = date.today().isoformat()
    assert today in result["file_path"]
    # Verify ordering: file written to disk before thumbnail attempted
    assert call_order == ["file_write", "generate_thumbnail"]


@pytest.mark.anyio
@respx.mock
async def test_get_image_error_paths_still_return_dicts(templates_dir, output_dir):
    """Verify all error paths (pending, running, failed, unreachable) still return error dicts."""
    # Pending
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_PENDING))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert isinstance(result, dict)
    assert result["status"] == "error"

    # Running
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_RUNNING))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert isinstance(result, dict)
    assert result["status"] == "error"

    # Failed
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_FAILED))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert isinstance(result, dict)
    assert result["status"] == "error"

    # Unreachable
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(side_effect=httpx.ConnectError("Connection refused"))
    result = await slop_studio.comfyui.get_image("abc-123")
    assert isinstance(result, dict)
    assert result["status"] == "error"


# -- Injection guard tests --


@pytest.mark.anyio
async def test_inject_inputs_missing_node_id_skips(caplog):
    """_inject_inputs skips gracefully when node_id is not in workflow."""
    workflow = {"6": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}}}
    meta_inputs = {
        "prompt": {"node_id": "99", "field": "text", "type": "required"},
    }
    await slop_studio.comfyui._inject_inputs(workflow, meta_inputs, {"prompt": "hello"})
    # Node 6 should be untouched
    assert workflow["6"]["inputs"]["text"] == ""
    assert "not found in workflow" in caplog.text


@pytest.mark.anyio
async def test_inject_inputs_missing_inputs_key_skips(caplog):
    """_inject_inputs skips when target node has no 'inputs' sub-key."""
    workflow = {"6": {"class_type": "CLIPTextEncode"}}  # no "inputs" key
    meta_inputs = {
        "prompt": {"node_id": "6", "field": "text", "type": "required"},
    }
    await slop_studio.comfyui._inject_inputs(workflow, meta_inputs, {"prompt": "hello"})
    assert "inputs" not in workflow["6"]
    assert "no 'inputs' key" in caplog.text


@pytest.mark.anyio
async def test_inject_inputs_incomplete_definition_skips(caplog):
    """_inject_inputs skips when input_def is missing node_id or field."""
    workflow = {"6": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}}}
    meta_inputs = {
        "prompt": {"field": "text", "type": "required"},  # missing node_id
    }
    await slop_studio.comfyui._inject_inputs(workflow, meta_inputs, {"prompt": "hello"})
    assert workflow["6"]["inputs"]["text"] == ""
    assert "Incomplete input definition" in caplog.text


def test_inject_resolution_invalid_aspect_ratio_skips(caplog):
    """_inject_resolution skips when aspect_ratio not in meta."""
    workflow = {"5": {"class_type": "EmptyLatentImage", "inputs": {"width": 1024, "height": 1024}}}
    meta = {
        "aspect_ratios": {"1:1": {"width": 1024, "height": 1024}},
        "resolution_nodes": [{"node_id": "5", "width_field": "width", "height_field": "height"}],
    }
    slop_studio.comfyui._inject_resolution(workflow, meta, "5:3")
    assert workflow["5"]["inputs"]["width"] == 1024  # unchanged
    assert "not found in meta" in caplog.text


def test_inject_resolution_missing_inputs_key_skips(caplog):
    """_inject_resolution skips when resolution node has no 'inputs' key."""
    workflow = {"5": {"class_type": "EmptyLatentImage"}}  # no "inputs" key
    meta = {
        "aspect_ratios": {"16:9": {"width": 1344, "height": 768}},
        "resolution_nodes": [{"node_id": "5", "width_field": "width", "height_field": "height"}],
    }
    slop_studio.comfyui._inject_resolution(workflow, meta, "16:9")
    assert "inputs" not in workflow["5"]
    assert "no 'inputs' key" in caplog.text


def test_inject_resolution_missing_node_skips(caplog):
    """_inject_resolution skips when resolution node_id not in workflow."""
    workflow = {"5": {"class_type": "EmptyLatentImage", "inputs": {"width": 1024, "height": 1024}}}
    meta = {
        "aspect_ratios": {"16:9": {"width": 1344, "height": 768}},
        "resolution_nodes": [{"node_id": "99", "width_field": "width", "height_field": "height"}],
    }
    slop_studio.comfyui._inject_resolution(workflow, meta, "16:9")
    assert workflow["5"]["inputs"]["width"] == 1024  # unchanged
    assert "not found in workflow" in caplog.text


def test_inject_resolution_field_map_writes_string_value():
    """_inject_resolution with field_map writes dims[src_key] into node.inputs[dest_field].

    Covers the Gemini-style API-node case where aspect_ratio is a string
    field on the node, not integer width/height.
    """
    workflow = {"35": {"class_type": "GeminiImage2Node", "inputs": {"aspect_ratio": "1:1"}}}
    meta = {
        "aspect_ratios": {"3:4": {"aspect_ratio": "3:4"}, "16:9": {"aspect_ratio": "16:9"}},
        "resolution_nodes": [{"node_id": "35", "field_map": {"aspect_ratio": "aspect_ratio"}}],
    }
    slop_studio.comfyui._inject_resolution(workflow, meta, "3:4")
    assert workflow["35"]["inputs"]["aspect_ratio"] == "3:4"


def test_inject_resolution_field_map_multiple_fields():
    """field_map can patch more than one field from a single dims dict."""
    workflow = {"35": {"class_type": "Node", "inputs": {"ratio": "", "res": ""}}}
    meta = {
        "aspect_ratios": {"widescreen": {"ar": "16:9", "res": "2K"}},
        "resolution_nodes": [{"node_id": "35", "field_map": {"ar": "ratio", "res": "res"}}],
    }
    slop_studio.comfyui._inject_resolution(workflow, meta, "widescreen")
    assert workflow["35"]["inputs"]["ratio"] == "16:9"
    assert workflow["35"]["inputs"]["res"] == "2K"


def test_inject_resolution_field_map_missing_source_key_skips_field(caplog):
    """field_map entry whose src_key isn't in dims logs and skips that field."""
    workflow = {"35": {"class_type": "Node", "inputs": {"a": "old", "b": "old"}}}
    meta = {
        "aspect_ratios": {"x": {"a": "new"}},  # 'b' missing
        "resolution_nodes": [{"node_id": "35", "field_map": {"a": "a", "b": "b"}}],
    }
    slop_studio.comfyui._inject_resolution(workflow, meta, "x")
    assert workflow["35"]["inputs"]["a"] == "new"
    assert workflow["35"]["inputs"]["b"] == "old"
    assert "missing key 'b'" in caplog.text


# -- Filename collision test --


@pytest.mark.anyio
@respx.mock
async def test_get_image_filename_collision_appends_suffix(templates_dir, output_dir):
    from datetime import date

    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))

    # Pre-create a file that will collide
    today = date.today().isoformat()
    date_dir = output_dir / today
    date_dir.mkdir(parents=True, exist_ok=True)
    (date_dir / "ComfyUI_00042_.png").write_bytes(b"existing")

    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["status"] == "success"
    # Should have a suffixed filename
    assert result["file_path"].endswith("ComfyUI_00042__001.png")
    # Both files should exist
    assert (date_dir / "ComfyUI_00042_.png").exists()
    assert (date_dir / "ComfyUI_00042__001.png").exists()


# ---------------------------------------------------------------------------
# Image input support tests
# ---------------------------------------------------------------------------

EDIT_WORKFLOW = {
    "1": {
        "class_type": "LoadImage",
        "inputs": {"image": "placeholder.png", "upload": "image"},
    },
    "6": {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": "", "clip": ["4", 0]},
    },
}

EDIT_META = {
    "name": "test_edit_template",
    "model": "test-model",
    "description": "Test edit template with image input",
    "expected_duration": "30 seconds",
    "inputs": {
        "prompt": {
            "node_id": "6",
            "field": "text",
            "type": "required",
            "description": "Edit instruction",
        },
        "image": {
            "node_id": "1",
            "field": "image",
            "type": "required",
            "input_type": "image",
            "description": "Source image to edit",
        },
    },
}


def _create_test_image(path):
    """Create a minimal valid PNG file for testing."""
    from PIL import Image

    Image.new("RGB", (10, 10), "red").save(path)


@pytest.mark.anyio
@respx.mock
async def test_queue_prompt_with_image_input(templates_dir, tmp_path):
    """Image inputs are uploaded before injection into the workflow."""
    write_template(templates_dir, "test_edit_template", EDIT_WORKFLOW, EDIT_META)
    img_path = tmp_path / "photo.png"
    _create_test_image(img_path)

    respx.post(f"{COMFYUI_URL}/upload/image").mock(
        return_value=httpx.Response(200, json={"name": "abc123.png", "subfolder": "", "type": "input"})
    )
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "edit-001", "number": 1, "node_errors": {}})
    )

    result = await slop_studio.comfyui.queue_prompt(
        "test_edit_template",
        {"prompt": "make it blue", "image": str(img_path)},
    )

    assert result["status"] == "success"
    assert result["prompt_id"] == "edit-001"

    # Verify upload was called
    upload_call = respx.calls[0]
    assert "/upload/image" in str(upload_call.request.url)

    # Verify the injected filename in the prompt
    prompt_call = respx.calls[1]
    body = json.loads(prompt_call.request.content)
    assert body["prompt"]["1"]["inputs"]["image"] == "abc123.png"
    assert body["prompt"]["6"]["inputs"]["text"] == "make it blue"


@pytest.mark.anyio
async def test_upload_rejects_non_image(templates_dir, tmp_path):
    """Non-image files are rejected before upload."""
    write_template(templates_dir, "test_edit_template", EDIT_WORKFLOW, EDIT_META)
    fake = tmp_path / "not_an_image.png"
    fake.write_text("this is not an image")

    result = await slop_studio.comfyui.queue_prompt(
        "test_edit_template",
        {"prompt": "edit me", "image": str(fake)},
    )

    assert result["status"] == "error"
    assert result["error_type"] == "validation"
    assert "not a valid image" in result["error"]


@pytest.mark.anyio
async def test_upload_rejects_missing_file(templates_dir):
    """Missing files are rejected."""
    write_template(templates_dir, "test_edit_template", EDIT_WORKFLOW, EDIT_META)

    result = await slop_studio.comfyui.queue_prompt(
        "test_edit_template",
        {"prompt": "edit me", "image": "/nonexistent/path.png"},
    )

    assert result["status"] == "error"
    assert result["error_type"] == "validation"
    assert "not found" in result["error"]


@pytest.mark.anyio
@respx.mock
async def test_upload_failure_returns_transient_error(templates_dir, tmp_path):
    """Upload failure (ComfyUI down) returns transient error."""
    write_template(templates_dir, "test_edit_template", EDIT_WORKFLOW, EDIT_META)
    img_path = tmp_path / "photo.png"
    _create_test_image(img_path)

    respx.post(f"{COMFYUI_URL}/upload/image").mock(side_effect=httpx.ConnectError("Connection refused"))

    result = await slop_studio.comfyui.queue_prompt(
        "test_edit_template",
        {"prompt": "edit me", "image": str(img_path)},
    )

    assert result["status"] == "error"
    assert result["error_type"] == "unreachable"
    assert result["retry_suggested"] is True


@pytest.mark.anyio
@respx.mock
async def test_text_only_template_unaffected(sample_templates):
    """Existing text-only templates work unchanged (backwards compat)."""
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "text-001", "number": 1, "node_errors": {}})
    )

    result = await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "a cat"})

    assert result["status"] == "success"
    assert result["prompt_id"] == "text-001"
    # No upload call should have been made
    assert len(respx.calls) == 1
    assert "/prompt" in str(respx.calls[0].request.url)


@pytest.mark.anyio
@respx.mock
async def test_optional_image_not_provided(templates_dir):
    """Optional image input that isn't provided is skipped gracefully."""
    meta_with_optional = {
        **EDIT_META,
        "inputs": {
            "prompt": EDIT_META["inputs"]["prompt"],
            "image": {
                **EDIT_META["inputs"]["image"],
                "type": "optional",
            },
        },
    }
    write_template(templates_dir, "test_edit_template", EDIT_WORKFLOW, meta_with_optional)

    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "opt-001", "number": 1, "node_errors": {}})
    )

    # Only provide prompt, omit image
    result = await slop_studio.comfyui.queue_prompt("test_edit_template", {"prompt": "generate something"})

    assert result["status"] == "success"
    # Only the /prompt call, no /upload/image
    assert len(respx.calls) == 1


# ---------------------------------------------------------------------------
# generate_thumbnail tests
# ---------------------------------------------------------------------------


def _make_test_image(width: int, height: int, mode: str = "RGB") -> bytes:
    """Create a test image and return as PNG bytes."""
    from PIL import Image as PILImage

    if mode == "RGBA":
        color = (255, 0, 0, 128)
    elif mode == "P":
        # Create RGB first, then convert to palette mode
        img = PILImage.new("RGB", (width, height), color=(255, 0, 0))
        img = img.convert("P")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    elif mode == "L":
        color = 128
    else:
        color = (255, 0, 0)
    img = PILImage.new(mode, (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_generate_thumbnail_large_rgb():
    """2048x2048 RGB PNG -> base64 JPEG fitting within 256x256."""
    from PIL import Image as PILImage

    image_bytes = _make_test_image(2048, 2048)
    result = slop_studio.comfyui.generate_thumbnail(image_bytes)

    # Decode and verify
    decoded = base64.b64decode(result)
    img = PILImage.open(io.BytesIO(decoded))
    assert img.format == "JPEG"
    assert img.size[0] <= 256
    assert img.size[1] <= 256


def test_generate_thumbnail_landscape_aspect_ratio():
    """2048x1024 landscape -> preserves aspect ratio (256x128)."""
    from PIL import Image as PILImage

    image_bytes = _make_test_image(2048, 1024)
    result = slop_studio.comfyui.generate_thumbnail(image_bytes)

    decoded = base64.b64decode(result)
    img = PILImage.open(io.BytesIO(decoded))
    assert img.size == (256, 128)


def test_generate_thumbnail_portrait_aspect_ratio():
    """1024x2048 portrait -> preserves aspect ratio (128x256)."""
    from PIL import Image as PILImage

    image_bytes = _make_test_image(1024, 2048)
    result = slop_studio.comfyui.generate_thumbnail(image_bytes)

    decoded = base64.b64decode(result)
    img = PILImage.open(io.BytesIO(decoded))
    assert img.size == (128, 256)


def test_generate_thumbnail_rgba_converts_to_rgb():
    """RGBA image -> converts to RGB, valid JPEG output."""
    from PIL import Image as PILImage

    image_bytes = _make_test_image(800, 600, mode="RGBA")
    result = slop_studio.comfyui.generate_thumbnail(image_bytes)

    decoded = base64.b64decode(result)
    img = PILImage.open(io.BytesIO(decoded))
    assert img.format == "JPEG"
    assert img.mode == "RGB"


def test_generate_thumbnail_palette_mode_converts_to_rgb():
    """Palette-mode (P) image -> converts to RGB, valid output."""
    from PIL import Image as PILImage

    image_bytes = _make_test_image(800, 600, mode="P")
    result = slop_studio.comfyui.generate_thumbnail(image_bytes)

    decoded = base64.b64decode(result)
    img = PILImage.open(io.BytesIO(decoded))
    assert img.format == "JPEG"
    assert img.mode == "RGB"


def test_generate_thumbnail_small_image_no_upscale():
    """256x256 small image -> NOT upscaled, dimensions remain 256x256."""
    from PIL import Image as PILImage

    image_bytes = _make_test_image(256, 256)
    result = slop_studio.comfyui.generate_thumbnail(image_bytes)

    decoded = base64.b64decode(result)
    img = PILImage.open(io.BytesIO(decoded))
    assert img.size == (256, 256)


def test_generate_thumbnail_output_under_100kb():
    """Output base64 decodes to valid JPEG under 100KB."""
    image_bytes = _make_test_image(2048, 2048)
    result = slop_studio.comfyui.generate_thumbnail(image_bytes)

    decoded = base64.b64decode(result)
    assert len(decoded) < 100_000  # under 100KB


def test_generate_thumbnail_corrupt_input_raises():
    """Corrupt/invalid image bytes -> raises PIL.UnidentifiedImageError."""
    from PIL import UnidentifiedImageError

    with pytest.raises(UnidentifiedImageError):
        slop_studio.comfyui.generate_thumbnail(b"not an image at all")


def test_generate_thumbnail_empty_bytes_raises():
    """Empty bytes -> raises ValueError."""
    with pytest.raises(ValueError, match="empty"):
        slop_studio.comfyui.generate_thumbnail(b"")


# --- LocalBackend.view() input sanitization (Story 6.2 follow-up) ---


@pytest.mark.anyio
async def test_local_backend_view_rejects_empty_filename():
    """view() raises ValueError for empty filenames (nothing left after basename)."""
    from slop_studio.backends.local import LocalBackend

    backend = LocalBackend()
    with pytest.raises(ValueError, match="Invalid filename"):
        await backend.view("")


@pytest.mark.anyio
@pytest.mark.parametrize("bad", [".", "..", "./", "../"])
async def test_local_backend_view_rejects_dot_only_filenames(bad):
    """Names that basename to '.' or '..' must raise rather than reach ComfyUI."""
    from slop_studio.backends.local import LocalBackend

    backend = LocalBackend()
    with pytest.raises(ValueError, match="Invalid filename"):
        await backend.view(bad)


@pytest.mark.anyio
@respx.mock
async def test_local_backend_view_strips_path_components():
    """Path traversal segments are stripped — ComfyUI only sees the basename."""
    import slop_studio.backends.local as _local
    from slop_studio.backends.local import LocalBackend

    route = respx.get(f"{_local.COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=b"fake-bytes"))
    backend = LocalBackend()
    result = await backend.view("../../../etc/passwd")

    assert result == b"fake-bytes"
    assert route.called
    # The request URL must show only "passwd" — no traversal segments leaked.
    sent_url = str(route.calls[0].request.url)
    assert "filename=passwd" in sent_url
    assert ".." not in sent_url
    assert "etc" not in sent_url


# ===========================================================================
# Story 6.7 — Local backend tags its error dicts with backend="local".
# ===========================================================================


@pytest.mark.anyio
async def test_local_queue_prompt_template_not_found_tags_backend_local(templates_dir):
    # AC #24 — terminal_error paths in local.queue_prompt emit backend="local".
    import slop_studio.backends.local as _local

    result = await _local.queue_prompt("nonexistent-template-xyz", {})
    assert result["status"] == "error"
    assert result["backend"] == "local"


@pytest.mark.anyio
async def test_local_check_next_job_empty_list_tags_backend_local():
    # AC #24 — empty-list terminal_error emits backend="local".
    import slop_studio.backends.local as _local

    result = await _local.check_next_job([], 0)
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["backend"] == "local"


@pytest.mark.anyio
async def test_local_get_image_malformed_prompt_id_tags_backend_local(templates_dir):
    # AC #24 — get_image with a prompt_id that has no completed job triggers
    # a terminal_error path; asserts backend="local" is tagged.
    import slop_studio.backends.local as _local

    result = await _local.get_image("local:nonexistent-prompt-xyz")
    assert result["status"] == "error"
    assert result["backend"] == "local"


# ---------------------------------------------------------------------------
# 3D output retrieval (SaveGLB "3d" output key) — image-to-3D templates
# ---------------------------------------------------------------------------

HISTORY_COMPLETED_WITH_GLB = {
    "abc-123": {
        "outputs": {"1": {"3d": [{"filename": "Trellis2_3D_00001_.glb", "subfolder": "", "type": "output"}]}},
        "status": {"status_str": "success", "completed": True, "messages": []},
    }
}

FAKE_GLB_BYTES = b"glTF\x02\x00\x00\x00not-a-real-mesh"


def test_first_output_file_empty_outputs():
    from slop_studio.backends.local import _first_output_file

    assert _first_output_file({}) == (None, "")


def test_first_output_file_finds_3d_key():
    from slop_studio.backends.local import _first_output_file

    outputs = {"1": {"3d": [{"filename": "mesh.glb", "subfolder": "3d"}]}}
    assert _first_output_file(outputs) == ("mesh.glb", "3d")


def test_first_output_file_prefers_images_over_other_keys():
    """An image-producing node wins so image templates keep their old behaviour."""
    from slop_studio.backends.local import _first_output_file

    outputs = {
        "1": {"3d": [{"filename": "mesh.glb", "subfolder": ""}]},
        "9": {"images": [{"filename": "render.png", "subfolder": ""}]},
    }
    assert _first_output_file(outputs) == ("render.png", "")


def test_first_output_file_accepts_bare_string_entries():
    """The cloud backend can hand back filenames rather than dicts."""
    from slop_studio.backends.local import _first_output_file

    assert _first_output_file({"9": {"images": ["cloud_out.png"]}}) == ("cloud_out.png", "")


def test_first_output_file_ignores_non_dict_node_outputs():
    from slop_studio.backends.local import _first_output_file

    outputs = {"7": ["junk"], "9": {"images": [{"filename": "ok.png"}]}}
    assert _first_output_file(outputs) == ("ok.png", "")


def test_is_thumbnailable():
    from slop_studio.backends.local import _is_thumbnailable

    assert _is_thumbnailable("a.png") is True
    assert _is_thumbnailable("A.JPEG") is True
    assert _is_thumbnailable("mesh.glb") is False
    assert _is_thumbnailable("noext") is False


@pytest.mark.anyio
@respx.mock
async def test_get_image_saves_glb_from_3d_output_key(templates_dir, output_dir):
    """SaveGLB reports its file under the '3d' key, not 'images'."""
    from datetime import date
    from pathlib import Path

    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_GLB))
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_GLB_BYTES))

    result = await slop_studio.comfyui.get_image("abc-123")

    assert result["status"] == "success"
    today = date.today().isoformat()
    assert result["file_path"] == str(output_dir / today / "Trellis2_3D_00001_.glb")
    assert Path(result["file_path"]).read_bytes() == FAKE_GLB_BYTES


@pytest.mark.anyio
@respx.mock
async def test_get_image_skips_thumbnail_for_glb(templates_dir, output_dir, monkeypatch):
    """A mesh is not a raster image — PIL is never handed its bytes."""
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_GLB))
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_GLB_BYTES))
    monkeypatch.setattr(
        slop_studio.comfyui,
        "generate_thumbnail",
        lambda *a, **kw: pytest.fail("generate_thumbnail called for a .glb"),
    )

    result = await slop_studio.comfyui.get_image("abc-123", include_base64=True)

    assert result["status"] == "success"
    assert "thumbnail_base64" not in result


@pytest.mark.anyio
@respx.mock
async def test_get_image_still_thumbnails_images(templates_dir, output_dir):
    """Regression guard: the suffix gate must not block ordinary image outputs."""
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_COMPLETED_WITH_IMAGE)
    )
    respx.get(f"{COMFYUI_URL}/view").mock(return_value=httpx.Response(200, content=FAKE_IMAGE_BYTES))

    result = await slop_studio.comfyui.get_image("abc-123", include_base64=True)

    assert result["status"] == "success"
    assert result["thumbnail_base64"]


# ── enum inputs and explicit seeds ──

ENUM_WORKFLOW = {
    **SAMPLE_WORKFLOW,
    "4": {"class_type": "UNETLoader", "inputs": {"unet_name": "base.safetensors"}},
    "8": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {"model": ["4", 0], "lora_name": "placeholder.safetensors", "strength_model": 1.0},
    },
}

ENUM_META = {
    **SAMPLE_META,
    "name": "enum_template",
    "inputs": {
        "prompt": {"node_id": "6", "field": "text", "type": "required", "description": "Prompt text"},
        "seed": {"node_id": "3", "field": "seed", "type": "optional", "description": "Sampler seed"},
        "style": {
            "node_id": "8",
            "field": "lora_name",
            "type": "optional",
            "input_type": "enum",
            "default": "none",
            "prompt_input": "prompt",
            "description": "Style LoRA",
            "options": {
                "none": {},
                "inky": {
                    "value": "inky.safetensors",
                    "prompt_suffix": "ink wash style",
                    "patches": [{"node_id": "3", "field": "model", "value": ["8", 0]}],
                },
                "dotty": {
                    "value": "dotty.safetensors",
                    "prompt_prefix": "stippled",
                    "patches": [{"node_id": "3", "field": "model", "value": ["8", 0]}],
                },
            },
        },
    },
}


@pytest.fixture
def enum_templates(templates_dir):
    write_template(templates_dir, "enum_template", ENUM_WORKFLOW, ENUM_META)
    return templates_dir


async def _submit(inputs, **kwargs):
    """Queue enum_template and return the workflow ComfyUI received."""
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    result = await slop_studio.comfyui.queue_prompt("enum_template", inputs, **kwargs)
    if result["status"] != "success":
        return result
    return json.loads(respx.calls.last.request.content)["prompt"]


@pytest.mark.anyio
@respx.mock
async def test_enum_option_injects_value_patches_and_suffix(enum_templates):
    workflow = await _submit({"prompt": "a martini glass", "style": "inky"})

    assert workflow["8"]["inputs"]["lora_name"] == "inky.safetensors"
    # The patch rewires the sampler onto the LoRA loader.
    assert workflow["3"]["inputs"]["model"] == ["8", 0]
    assert workflow["6"]["inputs"]["text"] == "a martini glass, ink wash style"


@pytest.mark.anyio
@respx.mock
async def test_enum_option_prompt_prefix_leads_the_prompt(enum_templates):
    workflow = await _submit({"prompt": "a martini glass", "style": "dotty"})

    assert workflow["6"]["inputs"]["text"] == "stippled, a martini glass"


@pytest.mark.anyio
@respx.mock
async def test_enum_option_without_value_leaves_workflow_untouched(enum_templates):
    """'none' has no value and no patches — the bare model stays wired up."""
    workflow = await _submit({"prompt": "a martini glass", "style": "none"})

    assert workflow["8"]["inputs"]["lora_name"] == "placeholder.safetensors"
    assert workflow["3"]["inputs"]["model"] == ["4", 0]
    assert workflow["6"]["inputs"]["text"] == "a martini glass"


@pytest.mark.anyio
@respx.mock
async def test_enum_default_applies_when_input_omitted(enum_templates):
    workflow = await _submit({"prompt": "a martini glass"})

    assert workflow["3"]["inputs"]["model"] == ["4", 0]
    assert workflow["6"]["inputs"]["text"] == "a martini glass"


@pytest.mark.anyio
@respx.mock
async def test_unknown_enum_option_returns_terminal_error(enum_templates):
    result = await _submit({"prompt": "a martini glass", "style": "sketchy"})

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert "sketchy" in result["error"]
    assert "inky" in result["error"]


@pytest.mark.anyio
@respx.mock
async def test_explicit_seed_survives_randomization(enum_templates, monkeypatch):
    monkeypatch.setattr(slop_studio.comfyui.random, "randint", lambda a, b: 42)

    workflow = await _submit({"prompt": "a martini glass", "seed": 12345})

    assert workflow["3"]["inputs"]["seed"] == 12345


@pytest.mark.anyio
@respx.mock
async def test_omitted_seed_is_still_randomized(enum_templates, monkeypatch):
    monkeypatch.setattr(slop_studio.comfyui.random, "randint", lambda a, b: 42)

    workflow = await _submit({"prompt": "a martini glass"})

    assert workflow["3"]["inputs"]["seed"] == 42


@pytest.mark.anyio
@respx.mock
@pytest.mark.parametrize("choice", [["inky"], {"name": "inky"}, 7])
async def test_non_string_enum_choice_returns_terminal_error(enum_templates, choice):
    """A dict/list choice would make the option lookup raise TypeError, which
    safe_tool would report as a retryable internal_error rather than bad input."""
    result = await _submit({"prompt": "a martini glass", "style": choice})

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False


# ── number inputs ──

NUMBER_WORKFLOW = {
    **SAMPLE_WORKFLOW,
    "18": {"class_type": "Flux3Values", "inputs": {"values": "0.5", "pairing": "mix2"}},
}

NUMBER_META = {
    **SAMPLE_META,
    "name": "number_template",
    "inputs": {
        **SAMPLE_META["inputs"],
        "t": {
            "node_id": "18",
            "field": "values",
            "type": "optional",
            "input_type": "number",
            "minimum": 0,
            "maximum": 1,
            "decimals": 2,
            "default": 0.5,
            "as_string": True,
            "description": "Mix weight",
        },
    },
}


@pytest.fixture
def number_templates(templates_dir):
    write_template(templates_dir, "number_template", NUMBER_WORKFLOW, NUMBER_META)
    return templates_dir


async def _submit_number(inputs, template="number_template"):
    """Queue a number-input template and return the workflow ComfyUI received."""
    respx.post(f"{COMFYUI_URL}/prompt").mock(
        return_value=httpx.Response(200, json={"prompt_id": "abc-123", "number": 1, "node_errors": {}})
    )
    result = await slop_studio.comfyui.queue_prompt(template, inputs)
    if result["status"] != "success":
        return result
    return json.loads(respx.calls.last.request.content)["prompt"]


@pytest.mark.anyio
@respx.mock
@pytest.mark.parametrize(
    "t, expected",
    [(0, "0"), (1, "1"), (0.37, "0.37"), ("0.37", "0.37"), (0.5, "0.5")],
)
async def test_number_input_in_range_is_injected_as_one_string(number_templates, t, expected):
    workflow = await _submit_number({"prompt": "a barn", "t": t})

    assert workflow["18"]["inputs"]["values"] == expected


@pytest.mark.anyio
@respx.mock
async def test_omitted_number_input_injects_its_default(number_templates):
    workflow = await _submit_number({"prompt": "a barn"})

    assert workflow["18"]["inputs"]["values"] == "0.5"


@pytest.mark.anyio
@respx.mock
@pytest.mark.parametrize(
    "t",
    [1.5, -0.1, 0.333, "0.25, 0.75", "abc", True, [0.5], float("nan"), "inf"],
)
async def test_out_of_kind_number_input_is_refused_before_any_post(number_templates, t):
    result = await _submit_number({"prompt": "a barn", "t": t})

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_inputs"
    assert result["retry_suggested"] is False
    assert result["error"].startswith("Input 't' must be a number from 0 to 1 with at most 2 decimal places, got ")
    assert not respx.calls


@pytest.mark.anyio
@respx.mock
async def test_out_of_kind_number_input_is_refused_before_an_image_upload(templates_dir, tmp_path):
    """Refusal comes before _inject_inputs, so an image input is never uploaded."""
    from PIL import Image

    image = tmp_path / "ref.png"
    Image.new("RGB", (8, 8)).save(image)
    workflow = {**NUMBER_WORKFLOW, "9": {"class_type": "LoadImage", "inputs": {"image": ""}}}
    meta = {
        **NUMBER_META,
        "inputs": {
            **NUMBER_META["inputs"],
            "image": {"node_id": "9", "field": "image", "type": "required", "input_type": "image"},
        },
    }
    write_template(templates_dir, "number_template", workflow, meta)
    respx.post(f"{COMFYUI_URL}/upload/image").mock(
        return_value=httpx.Response(200, json={"name": "ref.png", "subfolder": "", "type": "input"})
    )

    result = await _submit_number({"prompt": "a barn", "image": str(image), "t": 1.5})

    assert result["error_type"] == "invalid_inputs"
    assert not respx.calls


@pytest.mark.anyio
@respx.mock
@pytest.mark.parametrize("t, expected", [(0.37, "0.37"), (None, "0.5")])
async def test_mix_starter_writes_t_into_flux3_values(templates_dir, t, expected):
    """The shipped Mix template, queued at t 0.37 and with t omitted."""
    import shutil
    from pathlib import Path

    starter_dir = Path(__file__).resolve().parent.parent / "slop_studio" / "assets" / "starter-templates"
    name = "image_flux3_klein_distilled_mix2"
    for suffix in (".json", ".meta.json"):
        shutil.copy(starter_dir / f"{name}{suffix}", templates_dir / f"{name}{suffix}")

    inputs = {"prompt_1": "a clown in a barn", "prompt_2": "an alien in a barn", "seed": 101}
    if t is not None:
        inputs["t"] = t
    workflow = await _submit_number(inputs, template=name)

    assert workflow["18"]["class_type"] == "Flux3Values"
    assert workflow["18"]["inputs"]["values"] == expected
    assert workflow["18"]["inputs"]["pairing"] == "mix2"
    assert workflow["7"]["inputs"]["seed"] == 101


# ===========================================================================
# A missing custom node pack and a node's refusal come back as clear errors.
# ===========================================================================

MIX_WORKFLOW = {
    **SAMPLE_WORKFLOW,
    "4": {"class_type": "Flux3EncodeMarked", "inputs": {"text": "", "clip": ["2", 0]}},
    "10": {"class_type": "Flux3EncodeMarked", "inputs": {"text": "", "clip": ["2", 0]}},
    "18": {"class_type": "Flux3Values", "inputs": {"mode": "mix2", "t": 0.5}},
    "13": {"class_type": "Flux3Mix", "inputs": {"a": ["4", 0], "b": ["10", 0], "weights": ["18", 0]}},
}

MISSING_PACK_BODY = {
    "error": {
        "type": "missing_node_type",
        "message": "Node 'Flux3EncodeMarked' not found. The custom node may not be installed.",
        "details": "Node ID '#4'",
        "extra_info": {"node_id": "4", "class_type": "Flux3EncodeMarked", "node_title": "Flux3EncodeMarked"},
    },
    "node_errors": {},
}


def _assert_missing_pack_error(result):
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_workflow"
    assert result["retry_suggested"] is False
    assert "prompt_id" not in result
    message = result["error"]
    for class_type in ("Flux3EncodeMarked", "Flux3Mix", "Flux3Values"):
        assert class_type in message
    assert "Flux3 Steer pack (comfyui-flux3-steer)" in message
    assert "custom_nodes" in message
    assert "restart ComfyUI" in message
    assert "node #4" in message
    # Pack classes the workflow does not use are not listed.
    assert "Flux3Swap" not in message


@pytest.mark.anyio
@respx.mock
async def test_queue_prompt_missing_pack_names_classes_and_pack(templates_dir):
    write_template(templates_dir, "mix_template", MIX_WORKFLOW, SAMPLE_META)
    respx.post(f"{COMFYUI_URL}/prompt").mock(return_value=httpx.Response(400, json=MISSING_PACK_BODY))
    result = await slop_studio.comfyui.queue_prompt("mix_template", {"prompt": "hello"})
    _assert_missing_pack_error(result)
    assert result["error"] == (
        "ComfyUI has no node class 'Flux3EncodeMarked' (node #4). "
        "This workflow uses Flux3EncodeMarked, Flux3Mix, Flux3Values from the Flux3 Steer pack "
        "(comfyui-flux3-steer): install it under ComfyUI's custom_nodes and restart ComfyUI so it loads."
    )


@pytest.mark.anyio
@respx.mock
async def test_local_backend_submit_missing_pack_names_classes_and_pack(templates_dir):
    import slop_studio.backends.local as _local

    respx.post(f"{_local.COMFYUI_URL}/prompt").mock(return_value=httpx.Response(400, json=MISSING_PACK_BODY))
    result = await _local.LocalBackend().submit(json.loads(json.dumps(MIX_WORKFLOW)))
    _assert_missing_pack_error(result)
    assert result["backend"] == "local"


UNKNOWN_CLASS_BODY = {
    "error": {
        "type": "missing_node_type",
        "message": "Node 'FooNode' not found. The custom node may not be installed.",
        "details": "Node ID '#7'",
        "extra_info": {"node_id": "7", "class_type": "FooNode", "node_title": "FooNode"},
    },
    "node_errors": {},
}
UNKNOWN_CLASS_ERROR = (
    "ComfyUI has no node class 'FooNode' (node #7). Its custom node pack is not installed or not loaded in ComfyUI."
)


@pytest.mark.anyio
@respx.mock
async def test_queue_prompt_unknown_class_without_known_pack(sample_templates):
    respx.post(f"{COMFYUI_URL}/prompt").mock(return_value=httpx.Response(400, json=UNKNOWN_CLASS_BODY))
    result = await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_workflow"
    assert result["retry_suggested"] is False
    assert result["error"] == UNKNOWN_CLASS_ERROR


@pytest.mark.anyio
@respx.mock
async def test_local_backend_submit_unknown_class_without_known_pack(templates_dir):
    import slop_studio.backends.local as _local

    respx.post(f"{_local.COMFYUI_URL}/prompt").mock(return_value=httpx.Response(400, json=UNKNOWN_CLASS_BODY))
    result = await _local.LocalBackend().submit(dict(SAMPLE_WORKFLOW))
    assert result["status"] == "error"
    assert result["error_type"] == "invalid_workflow"
    assert result["retry_suggested"] is False
    assert result["error"] == UNKNOWN_CLASS_ERROR


@pytest.mark.anyio
@respx.mock
@pytest.mark.parametrize(
    "body",
    [
        "Invalid workflow " + "x" * 600,
        json.dumps({"error": {"type": "prompt_outputs_failed_validation", "message": "y" * 600}}),
        json.dumps(["not", "a", "dict"]),
        json.dumps({"error": {"type": "missing_node_type", "extra_info": "oops"}}),
    ],
)
async def test_queue_prompt_other_400_keeps_raw_body_cut_at_500(sample_templates, body):
    respx.post(f"{COMFYUI_URL}/prompt").mock(return_value=httpx.Response(400, text=body))
    result = await slop_studio.comfyui.queue_prompt("test_template", {"prompt": "hello"})
    assert result["error_type"] == "invalid_workflow"
    assert result["retry_suggested"] is False
    assert result["error"] == f"ComfyUI rejected the workflow: {body[:500]}"


@pytest.mark.anyio
@respx.mock
async def test_local_backend_submit_other_400_keeps_raw_body(templates_dir):
    import slop_studio.backends.local as _local

    respx.post(f"{_local.COMFYUI_URL}/prompt").mock(return_value=httpx.Response(400, text="Invalid workflow"))
    result = await _local.LocalBackend().submit(dict(SAMPLE_WORKFLOW))
    assert result["error_type"] == "invalid_workflow"
    assert result["retry_suggested"] is False
    assert result["error"] == "ComfyUI rejected the workflow: Invalid workflow"


@pytest.mark.anyio
@respx.mock
async def test_local_backend_submit_503_stays_transient(templates_dir):
    import slop_studio.backends.local as _local

    respx.post(f"{_local.COMFYUI_URL}/prompt").mock(return_value=httpx.Response(503, json=MISSING_PACK_BODY))
    result = await _local.LocalBackend().submit(dict(MIX_WORKFLOW))
    assert result["error_type"] == "unreachable"
    assert result["retry_suggested"] is True


MIX_REFUSAL_MESSAGE = (
    "prompt 2: the caption pads to 160 tokens but prompt 1 pads to 80, so a positional mix needs "
    "prompts of equal length. "
    + "Both captions are padded to a multiple of 80 tokens before mixing. " * 6
    + "Fix: give prompt 2 the same length as prompt 1 (cut it to 72 prompt tokens or fewer)."
)

HISTORY_REFUSED = {
    "abc-123": {
        "outputs": {},
        "status": {
            "status_str": "error",
            "completed": True,
            "messages": [
                ["execution_start", {"prompt_id": "abc-123"}],
                [
                    "execution_error",
                    {
                        "prompt_id": "abc-123",
                        "node_id": "13",
                        "node_type": "Flux3Mix",
                        "executed": ["1", "2", "4", "10", "18"],
                        "exception_message": MIX_REFUSAL_MESSAGE + "\n",
                        "exception_type": "ValueError",
                        "traceback": ["Traceback (most recent call last):\n", "..."],
                        "current_inputs": {},
                        "current_outputs": {},
                    },
                ],
            ],
        },
    }
}

EXPECTED_REFUSAL = f"Job failed in node #13 (Flux3Mix): ValueError: {MIX_REFUSAL_MESSAGE}"
REFUSAL_FIX_TAIL = "Fix: give prompt 2 the same length as prompt 1 (cut it to 72 prompt tokens or fewer)."


@pytest.mark.anyio
@respx.mock
async def test_check_job_node_refusal_carries_full_message(templates_dir):
    assert len(MIX_REFUSAL_MESSAGE) > 500
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_REFUSED))
    result = await slop_studio.comfyui.check_job("abc-123")
    assert result["status"] == "error"
    assert result["error_type"] == "generation_failed"
    assert result["retry_suggested"] is False
    assert result["error"] == EXPECTED_REFUSAL
    assert result["error"].endswith(REFUSAL_FIX_TAIL)


@pytest.mark.anyio
@respx.mock
async def test_get_image_node_refusal_carries_full_message(templates_dir, output_dir):
    respx.get(f"{COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=HISTORY_REFUSED))
    view = respx.get(f"{COMFYUI_URL}/view")
    result = await slop_studio.comfyui.get_image("abc-123")
    assert result["error_type"] == "generation_failed"
    assert result["retry_suggested"] is False
    assert result["error"] == EXPECTED_REFUSAL
    assert not view.called


@pytest.mark.anyio
@respx.mock
async def test_check_next_job_reports_node_refusal_on_first_poll(templates_dir, monkeypatch):
    import slop_studio.backends.local as _local

    sleep_calls = []

    async def mock_sleep(seconds):
        sleep_calls.append(seconds)

    monkeypatch.setattr(_local.asyncio, "sleep", mock_sleep)
    route = respx.get(f"{_local.COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_REFUSED)
    )
    result = await _local.check_next_job(["abc-123"], wait=30)
    assert route.call_count == 1
    assert sleep_calls == []
    assert result["status"] == "completed"
    assert result["remaining"] == []
    assert result["failed"] == [
        {
            "prompt_id": "abc-123",
            "error": EXPECTED_REFUSAL,
            "error_type": "generation_failed",
            "retry_suggested": False,
        }
    ]


@pytest.mark.anyio
@respx.mock
async def test_check_next_job_legacy_failure_is_retried_before_report(templates_dir, monkeypatch):
    import slop_studio.backends.local as _local

    async def mock_sleep(seconds):
        return None

    monkeypatch.setattr(_local.asyncio, "sleep", mock_sleep)
    route = respx.get(f"{_local.COMFYUI_URL}/history/abc-123").mock(
        return_value=httpx.Response(200, json=HISTORY_FAILED)
    )
    first = await _local.check_next_job(["abc-123"], wait=0)
    assert first["failed"] == []
    assert first["remaining"] == ["abc-123"]

    result = await _local.check_next_job(["abc-123"], wait=30)
    assert route.call_count == 1 + _local.MAX_FAILURE_RETRIES
    assert result["failed"][0]["error_type"] == "generation_failed"
    assert result["failed"][0]["retry_suggested"] is False
    assert result["failed"][0]["error"].startswith("Job failed: {")


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        (
            {"node_id": "13", "node_type": "Flux3Mix", "exception_type": "ValueError", "exception_message": " \n"},
            "Job failed in node #13 (Flux3Mix): ValueError",
        ),
        ({"node_id": "13", "node_type": "Flux3Mix", "exception_message": ""}, "Job failed in node #13 (Flux3Mix)"),
    ],
)
def test_node_refusal_with_empty_message_has_no_dangling_colon(detail, expected):
    import slop_studio.backends.local as _local

    assert _local._format_node_refusal(detail) == expected


@pytest.mark.anyio
@respx.mock
async def test_legacy_execution_error_keeps_str_cut_at_500(templates_dir):
    import slop_studio.backends.local as _local

    detail = {"message": "z" * 800, "node_id": "3"}
    history = {
        "abc-123": {
            "outputs": {},
            "status": {"status_str": "error", "completed": True, "messages": [["execution_error", detail]]},
        }
    }
    respx.get(f"{_local.COMFYUI_URL}/history/abc-123").mock(return_value=httpx.Response(200, json=history))
    result = await _local._fetch_job_status("abc-123")
    assert result == {"state": "failed", "error": f"Job failed: {str(detail)[:500]}"}
