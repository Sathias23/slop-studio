import asyncio
import base64
import copy
import hashlib
import io
import json
import logging
import os
import random
import time
import uuid
from datetime import date
from pathlib import Path

import httpx
from PIL import Image

from slop_studio.backends.base import Backend
from slop_studio.config import COMFYUI_URL, OUTPUT_DIR, TEMPLATES_DIR, get_comfy_cloud_api_key
from slop_studio.errors import terminal_error, transient_error
from slop_studio.templates import number_input_value, parse_number_input

logger = logging.getLogger(__name__)


def _err(reason: str, message: str) -> dict:
    """Local-backend terminal error — tags with ``backend="local"``."""
    return terminal_error(reason, message, backend="local")


def _trans(reason: str, message: str) -> dict:
    """Local-backend transient error — tags with ``backend="local"``."""
    return transient_error(reason, message, backend="local")


DEFAULT_POLL_INTERVAL = 3  # seconds between polls (FR16)
MAX_POLL_DURATION = 45  # maximum total polling time in seconds (FR16)
MAX_FAILURE_RETRIES = 3  # retry failed jobs this many times before reporting

# Comfy partner-API node classes that proxy upstream through ComfyUI's
# account-API infrastructure and therefore require extra_data.api_key_comfy_org
# on the /prompt payload. Without the key, the node itself 403s at execution
# even though /prompt accepts the job. Extend both mappings together when
# adding templates that wrap a new partner node class.
PARTNER_API_CLASS_LABELS: dict[str, str] = {
    "OpenAIGPTImage1": "OpenAI GPT Image",
    "OpenAIGPTImageNodeV2": "OpenAI GPT Image 2.5",
    "Flux2ProImageNode": "Flux 2 Pro",
    "Flux3ImageNode": "FLUX 3 Image",
    "GeminiImage2Node": "Google Gemini Image (Nano Banana)",
    "GeminiNanoBanana3": "Google Nano Banana 3",
    "LumaImageNode2": "Luma UNI-1 Image",
}
PARTNER_API_CLASS_TYPES = frozenset(PARTNER_API_CLASS_LABELS.keys())


def _workflow_partner_nodes(workflow: dict) -> list[str]:
    """Return sorted partner-API class_types present in the workflow.

    Empty list means no auth forwarding is required for this workflow.
    """
    seen = set()
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        class_type = node.get("class_type")
        if isinstance(class_type, str) and class_type in PARTNER_API_CLASS_TYPES:
            seen.add(class_type)
    return sorted(seen)


def _format_partner_nodes(class_types: list[str]) -> str:
    """Format partner class_types with human-friendly labels for error messages."""
    return ", ".join(f"{PARTNER_API_CLASS_LABELS[ct]} ({ct})" for ct in class_types)


# Custom node packs a shipped template depends on, keyed by the label an error
# message names. ComfyUI's /prompt reports only the FIRST class it does not
# know (``missing_node_type``), so the rest of a pack's classes in the workflow
# come from this table. Extend it when a template wraps a new pack.
CUSTOM_NODE_PACKS: dict[str, frozenset[str]] = {
    "Flux3 Steer pack (comfyui-flux3-steer)": frozenset(
        {
            "Flux3Passthrough",
            "Flux3Dump",
            "Flux3EncodeMarked",
            "Flux3Steer",
            "Flux3BuildDirection",
            "Flux3SaveDirection",
            "Flux3LoadDirection",
            "Flux3Inspect",
            "Flux3Blend",
            "Flux3Perturb",
            "Flux3Mix",
            "Flux3Swap",
            "Flux3AlignReport",
            "Flux3Values",
            "Flux3Strip",
        }
    ),
}


def _rejection_error(response: httpx.Response, workflow: dict) -> dict:
    """Turn ComfyUI's non-5xx /prompt rejection into a terminal error.

    A ``missing_node_type`` rejection names the unknown class and node and,
    when the class belongs to a known pack, every class the workflow uses from
    that pack plus how to install it. Any other body keeps the raw text, cut
    at 500 characters.
    """
    body = response.text
    fallback = _err("invalid_workflow", f"ComfyUI rejected the workflow: {body[:500]}")
    try:
        data = json.loads(body)
    except ValueError:
        return fallback
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, dict) or error.get("type") != "missing_node_type":
        return fallback
    extra = error.get("extra_info")
    if not isinstance(extra, dict):
        return fallback
    class_type = extra.get("class_type")
    if not isinstance(class_type, str) or not class_type:
        return fallback

    node_id = extra.get("node_id")
    head = f"ComfyUI has no node class '{class_type}'"
    if node_id not in (None, ""):
        head += f" (node #{node_id})"
    head += "."

    workflow_classes = {
        node.get("class_type")
        for node in workflow.values()
        if isinstance(node, dict) and isinstance(node.get("class_type"), str)
    }
    for pack, pack_classes in CUSTOM_NODE_PACKS.items():
        if class_type in pack_classes:
            used = sorted((workflow_classes & pack_classes) | {class_type})
            return _err(
                "invalid_workflow",
                f"{head} This workflow uses {', '.join(used)} from the {pack}: "
                "install it under ComfyUI's custom_nodes and restart ComfyUI so it loads.",
            )
    return _err(
        "invalid_workflow",
        f"{head} Its custom node pack is not installed or not loaded in ComfyUI.",
    )


# ComfyUI groups a node's saved files under a key naming the output kind:
# SaveImage/PreviewImage use "images", SaveGLB uses "3d" (the TRELLIS.2 and
# Pixal3D image-to-3D templates), SaveAudio "audio", video nodes "gifs"/"videos".
# Scanned in this order so an image-producing node still wins on a workflow that
# saves several kinds — preserving pre-3D behaviour for every image template.
_OUTPUT_COLLECTION_KEYS = ("images", "3d", "gifs", "videos", "audio")

# Suffixes generate_thumbnail can actually decode. A .glb from an image-to-3D
# template is a mesh, not a picture: skip the thumbnail rather than handing PIL
# bytes it will only reject.
_THUMBNAILABLE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff"}


def _first_output_file(outputs: dict) -> tuple[str | None, str]:
    """Return ``(filename, subfolder)`` for the first saved file in ``outputs``.

    ``outputs`` is ComfyUI's history payload: ``{node_id: {<kind>: [entry, ...]}}``.
    Entries are normally ``{"filename": ..., "subfolder": ...}`` dicts; the cloud
    backend can hand back bare filename strings, which are accepted too.
    Returns ``(None, "")`` when nothing usable is present.
    """
    for key in _OUTPUT_COLLECTION_KEYS:
        for node_output in outputs.values():
            if not isinstance(node_output, dict):
                continue
            for entry in node_output.get(key) or []:
                if isinstance(entry, dict):
                    filename = entry.get("filename")
                    if filename:
                        return filename, entry.get("subfolder", "") or ""
                elif isinstance(entry, str) and entry:
                    return entry, ""
    return None, ""


def _is_thumbnailable(filename: str) -> bool:
    """True when ``filename`` looks like a raster image PIL can open."""
    return os.path.splitext(filename)[1].lower() in _THUMBNAILABLE_SUFFIXES


def generate_thumbnail(image_bytes: bytes, max_size: int = 256, quality: int = 50) -> str:
    """Generate a base64-encoded JPEG thumbnail from raw image bytes.

    Resizes to fit within max_size x max_size pixels (preserving aspect ratio,
    never upscaling). Converts non-RGB modes (RGBA, P, L) to RGB for JPEG.

    Args:
        image_bytes: Raw image data (any PIL-supported format).
        max_size: Maximum dimension in pixels (default 256).
        quality: JPEG compression quality 1-95 (default 50).

    Returns:
        Base64-encoded JPEG string (no data URI prefix).

    Raises:
        PIL.UnidentifiedImageError: If image_bytes is not a valid image.
        ValueError: If image_bytes is empty.
    """
    if not image_bytes:
        raise ValueError("image_bytes is empty")

    img = Image.open(io.BytesIO(image_bytes))

    if img.mode != "RGB":
        img = img.convert("RGB")

    img.thumbnail((max_size, max_size))

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _verify_image(file_path: str) -> None:
    """Open and verify an image file. Blocking; call via asyncio.to_thread."""
    with Image.open(file_path) as img:
        img.verify()


async def _upload_image(file_path: str) -> str:
    """Upload a local image file to ComfyUI's input directory.

    Returns the ComfyUI filename for use in LoadImage nodes.
    Raises ValueError for invalid/missing files, httpx errors for upload failures.
    """
    if not os.path.isfile(file_path):
        raise ValueError(f"Image file not found: {file_path}")

    try:
        await asyncio.to_thread(_verify_image, file_path)
    except Exception as exc:
        raise ValueError(f"File is not a valid image: {file_path}") from exc

    ext = os.path.splitext(file_path)[1].lower() or ".png"
    mime_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".bmp": "image/bmp",
    }
    mime_type = mime_types.get(ext, "application/octet-stream")
    upload_name = f"{uuid.uuid4().hex[:12]}{ext}"

    # Read bytes off-thread — httpx's multipart reads from the file-like object
    # synchronously, so passing an open fd would block the event loop.
    image_bytes = await asyncio.to_thread(Path(file_path).read_bytes)

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{COMFYUI_URL}/upload/image",
            files={"image": (upload_name, image_bytes, mime_type)},
            data={"type": "input", "overwrite": "true"},
        )
        resp.raise_for_status()

    data = resp.json()
    if "name" not in data:
        raise ValueError(f"ComfyUI upload response missing 'name' key: {str(data)[:200]}")
    return data["name"]


async def _inject_inputs(workflow: dict, meta_inputs: dict, user_inputs: dict) -> None:
    """Inject user-provided input values into the workflow nodes in-place.

    For inputs with input_type: "image", uploads the file to ComfyUI first
    and injects the returned filename.
    """
    for input_name, value in user_inputs.items():
        if input_name not in meta_inputs:
            continue
        input_def = meta_inputs[input_name]
        node_id = input_def.get("node_id")
        field = input_def.get("field")
        if not node_id or not field:
            logger.error("Incomplete input definition for '%s': missing node_id or field", input_name)
            continue
        if node_id not in workflow:
            logger.error("Node '%s' referenced by input '%s' not found in workflow", node_id, input_name)
            continue
        if "inputs" not in workflow[node_id]:
            logger.error("Node '%s' has no 'inputs' key in workflow", node_id)
            continue

        if input_def.get("input_type") == "image":
            value = await _upload_image(value)

        workflow[node_id]["inputs"][field] = value


def _resolve_enum_inputs(meta_inputs: dict, user_inputs: dict) -> tuple[dict, list[dict]]:
    """Expand ``input_type: "enum"`` inputs into concrete values and patches.

    An enum input lets one user-facing choice drive several workflow fields —
    the Krea-2 ``style`` input picks a LoRA filename, rewires the sampler onto
    the LoRA loader, and appends the LoRA's trigger word to the prompt. Each
    option may declare:

    - ``value`` — written to the enum input's own ``node_id``/``field``.
      An option without one (e.g. ``"none"``) leaves that field untouched.
    - ``patches`` — extra ``{node_id, field, value}`` writes. ``value`` may be
      a ``[node_id, slot]`` pair, which rewires a link rather than setting a
      widget.
    - ``prompt_prefix`` / ``prompt_suffix`` — text joined onto the value of
      the input named by the enum's ``prompt_input`` (comma-separated, the
      same way the upstream workflow concatenates trigger words).

    Returns ``(effective_inputs, patches)``. Raises ``ValueError`` for an
    option the template doesn't declare — that's user input, and the callers
    turn it into a terminal ``invalid_inputs`` error.
    """
    effective = dict(user_inputs)
    patches: list[dict] = []

    for input_name, input_def in meta_inputs.items():
        if input_def.get("input_type") != "enum":
            continue
        options = input_def.get("options") or {}
        choice = user_inputs.get(input_name, input_def.get("default"))
        if choice is None:
            continue
        # Option names are strings (the validator enforces it), and callers can
        # pass arbitrary JSON — a dict/list choice would make the `in` lookup
        # raise TypeError, which would surface as a retryable internal_error
        # instead of the terminal invalid_inputs this raises.
        if not isinstance(choice, str) or choice not in options:
            raise ValueError(f"Unsupported {input_name} '{choice}'. Supported: {sorted(options)}")

        option = options[choice]
        if "value" in option:
            effective[input_name] = option["value"]
        else:
            effective.pop(input_name, None)
        patches.extend(option.get("patches", []))

        prompt_input = input_def.get("prompt_input")
        prefix = option.get("prompt_prefix")
        suffix = option.get("prompt_suffix")
        if prompt_input and (prefix or suffix):
            base = effective.get(prompt_input)
            if isinstance(base, str):
                parts = [p for p in (prefix, base.strip(), suffix) if p]
                effective[prompt_input] = ", ".join(parts)

    return effective, patches


def _resolve_number_inputs(meta_inputs: dict, user_inputs: dict) -> dict:
    """Check ``input_type: "number"`` inputs and turn them into injectable values.

    Each value must be one number (an ``int``/``float``, or a string holding
    one plain decimal) within the input's ``minimum``/``maximum`` and with at
    most ``decimals`` decimal places — see ``templates.parse_number_input``.
    It is written as plain decimal text when the input declares
    ``as_string`` (a STRING widget such as Flux3 Values' ``values``), else as
    an ``int``/``float``. An omitted (or ``null``) input takes the declared
    ``default``; without one the workflow's own value stays.

    Returns the effective inputs. Raises ``ValueError`` naming the allowed
    range for an out-of-kind value — that's user input, and the callers turn
    it into a terminal ``invalid_inputs`` error before anything is posted.
    """
    effective = dict(user_inputs)

    for input_name, input_def in meta_inputs.items():
        if not isinstance(input_def, dict) or input_def.get("input_type") != "number":
            continue
        value = user_inputs.get(input_name)
        if value is None:
            value = input_def.get("default")
        if value is None:
            effective.pop(input_name, None)
            continue
        parsed = parse_number_input(input_name, value, input_def)
        effective[input_name] = number_input_value(parsed, input_def)

    return effective


def _apply_patches(workflow: dict, patches: list[dict]) -> None:
    """Write enum-option patches into the workflow in-place.

    Mirrors ``_inject_inputs``' tolerance for stale references: a patch naming
    a node the workflow doesn't have is logged and skipped rather than
    aborting a submission that is otherwise valid.
    """
    for patch in patches:
        node_id = patch.get("node_id")
        field = patch.get("field")
        if not node_id or not field:
            logger.error("Incomplete patch (missing node_id or field): %s", patch)
            continue
        if node_id not in workflow or "inputs" not in workflow[node_id]:
            logger.error("Node '%s' referenced by patch not found in workflow", node_id)
            continue
        workflow[node_id]["inputs"][field] = patch.get("value")


def _injected_fields(meta_inputs: dict, user_inputs: dict) -> set[tuple[str, str]]:
    """Return the ``(node_id, field)`` pairs a submission writes explicitly.

    Used to keep ``_randomize_seeds`` off a seed the caller asked for.
    """
    pairs = set()
    for input_name in user_inputs:
        input_def = meta_inputs.get(input_name)
        if not input_def:
            continue
        node_id, field = input_def.get("node_id"), input_def.get("field")
        if node_id and field:
            pairs.add((node_id, field))
    return pairs


SEED_FIELDS = ("seed", "noise_seed")


def _seed_map(workflow: dict) -> dict:
    """Return ``{node_id: {seed_field: value}}`` for every seeded node.

    Reports what a graph actually carries, so a caller can record the
    effective seeds without re-deriving them from a template. Nodes with no
    seed field are omitted; a template with no seeded node yields ``{}``.
    Booleans are excluded so this agrees exactly with the Cenobite reader
    that extracts the same map back out of a saved PNG.
    """
    seeds: dict = {}
    for node_id, node in workflow.items():
        inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
        found = {
            key: inputs[key]
            for key in SEED_FIELDS
            if isinstance(inputs.get(key), int) and not isinstance(inputs.get(key), bool)
        }
        if found:
            seeds[str(node_id)] = found
    return seeds


def _workflow_sha256(workflow: dict) -> str | None:
    """SHA-256 of the canonicalised graph, or ``None`` if it will not serialise.

    Canonicalisation is sorted keys, no whitespace, no NaN/Infinity, so the
    digest is stable under key reordering and comparable to a digest taken
    from the same graph read back out of a saved PNG.
    """
    try:
        encoded = json.dumps(
            workflow, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
    except (TypeError, ValueError):
        logger.warning("Submitted workflow is not canonicalisable; omitting its hash")
        return None
    return hashlib.sha256(encoded).hexdigest()


def _provenance(workflow: dict) -> dict:
    """Effective-value export for a graph that is about to be submitted."""
    result: dict = {"effective_seeds": _seed_map(workflow)}
    digest = _workflow_sha256(workflow)
    if digest is not None:
        result["submitted_workflow_sha256"] = digest
    return result


def _randomize_seeds(workflow: dict, preserve: set[tuple[str, str]] | None = None) -> None:
    """Replace seed/noise_seed fields with random values to prevent cache hits.

    ``preserve`` holds ``(node_id, field)`` pairs the caller injected
    explicitly — a template that exposes a ``seed`` input would otherwise have
    the user's value overwritten here, making reproducible generations
    impossible. Every other seed is still randomized.

    Capped at int32 max (2**31 - 1) rather than int64 — OpenAI's
    OpenAIGPTImage1 node validates `seed` as int32 and rejects anything
    larger. 2.1B unique values is plenty of cache-collision headroom.

    Callers read the resulting effective seeds back with ``_seed_map``, which
    is the single source for what a graph actually carries.
    """
    preserve = preserve or set()
    for node_id, node in workflow.items():
        inputs = node.get("inputs", {})
        for key in SEED_FIELDS:
            if (node_id, key) in preserve:
                continue
            if key in inputs and isinstance(inputs[key], int):
                inputs[key] = random.randint(0, 2**31 - 1)


def _inject_resolution(workflow: dict, meta: dict, aspect_ratio: str | None) -> None:
    """Map aspect ratio label to dimensions and inject into resolution nodes.

    Two injection modes are supported per ``resolution_nodes`` entry:

    - Legacy width/height mode: ``{"node_id", "width_field", "height_field"}``
      patches ``dims["width"]`` / ``dims["height"]`` into the named fields.
      Used by flux-family templates where the workflow takes integer
      pixel dimensions.
    - ``field_map`` mode: ``{"node_id", "field_map": {src_key: dest_field}}``
      patches ``dims[src_key]`` into ``node.inputs[dest_field]`` for each
      entry in the map. Used by API-node templates whose ratio input is a
      string field (e.g. Gemini's ``aspect_ratio: "3:4"``).

    A single ``resolution_nodes`` entry must pick one mode; the validator
    rejects entries that declare both ``field_map`` and
    ``width_field``/``height_field`` at ``add_template``/``update_template``
    time. The ``field_map``-precedence behaviour below is a runtime safety
    net for hand-edited templates that bypass the validator.
    """
    if aspect_ratio is None:
        return

    aspect_ratios = meta.get("aspect_ratios", {})
    if aspect_ratio not in aspect_ratios:
        logger.error("Aspect ratio '%s' not found in meta (available: %s)", aspect_ratio, list(aspect_ratios.keys()))
        return

    dims = aspect_ratios[aspect_ratio]
    for res_node in meta.get("resolution_nodes", []):
        node_id = res_node.get("node_id")
        field_map = res_node.get("field_map")
        width_field = res_node.get("width_field")
        height_field = res_node.get("height_field")
        if not node_id or (not field_map and (not width_field or not height_field)):
            logger.error("Incomplete resolution_node definition: %s", res_node)
            continue
        if node_id not in workflow:
            logger.error("Resolution node '%s' not found in workflow", node_id)
            continue
        if "inputs" not in workflow[node_id]:
            logger.error("Resolution node '%s' has no 'inputs' key in workflow", node_id)
            continue
        if field_map:
            for src_key, dest_field in field_map.items():
                if src_key not in dims:
                    logger.error(
                        "Aspect ratio '%s' missing key '%s' required by resolution_node '%s'",
                        aspect_ratio,
                        src_key,
                        node_id,
                    )
                    continue
                workflow[node_id]["inputs"][dest_field] = dims[src_key]
        else:
            if "width" not in dims or "height" not in dims:
                logger.error(
                    "Aspect ratio '%s' missing 'width'/'height' required by resolution_node '%s'",
                    aspect_ratio,
                    node_id,
                )
                continue
            workflow[node_id]["inputs"][width_field] = dims["width"]
            workflow[node_id]["inputs"][height_field] = dims["height"]


async def queue_prompt(template_name: str, inputs: dict, aspect_ratio: str | None = None) -> dict:
    """Load a template, inject inputs, randomize seeds, and submit to ComfyUI."""
    workflow_path = Path(TEMPLATES_DIR) / f"{template_name}.json"
    meta_path = Path(TEMPLATES_DIR) / f"{template_name}.meta.json"

    if not workflow_path.is_file() or not meta_path.is_file():
        return _err("invalid_inputs", f"Template '{template_name}' not found")

    try:
        workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return _err("invalid_inputs", f"Failed to read template '{template_name}': {exc}")

    if not isinstance(workflow, dict):
        return _err(
            "invalid_inputs",
            f"Template '{template_name}' workflow is not a JSON object",
        )

    # Validate required inputs
    meta_inputs = meta.get("inputs", {})
    for input_name, input_def in meta_inputs.items():
        if input_def.get("type") == "required" and input_name not in inputs:
            return _err(
                "invalid_inputs",
                f"Missing required input '{input_name}': {input_def.get('description', '')}",
            )

    # Validate aspect ratio
    if aspect_ratio is not None and aspect_ratio not in meta.get("aspect_ratios", {}):
        supported = list(meta.get("aspect_ratios", {}).keys())
        return _err(
            "invalid_inputs",
            f"Unsupported aspect ratio '{aspect_ratio}'. Supported: {supported}",
        )

    # Partner-API nodes (OpenAI, BFL/Flux Pro, Gemini) proxy through ComfyUI's
    # account-API infrastructure even when executed locally, so /prompt needs
    # extra_data.api_key_comfy_org or the node 403s at execution. See
    # https://docs.comfy.org/development/comfyui-server/api-key-integration.
    # Detect on the raw workflow BEFORE _inject_inputs — partner detection
    # only looks at class_type, and _inject_inputs would otherwise spend time
    # uploading images to ComfyUI only to have the auth check fail immediately.
    partner_nodes = _workflow_partner_nodes(workflow)
    api_key = ""
    if partner_nodes:
        api_key = get_comfy_cloud_api_key()
        if not api_key:
            return _err(
                "auth_failed",
                f"Template uses partner-API node(s) ({_format_partner_nodes(partner_nodes)}) "
                "which require a ComfyUI account API key, but none is configured. "
                "Run `slop-studio auth --comfy-cloud` to set one, or add a "
                "'comfy_cloud': {'api_key': '...'} entry to "
                "~/.config/slop-studio/credentials.json. Get a key at "
                "https://platform.comfy.org/profile/api-keys.",
            )

    # Enum inputs expand into concrete field values plus extra node patches
    # before injection, so a style choice can also rewrite the prompt. Number
    # inputs are range-checked here too, so an out-of-kind value is refused
    # before any image upload or /prompt POST.
    try:
        inputs, patches = _resolve_enum_inputs(meta_inputs, inputs)
        inputs = _resolve_number_inputs(meta_inputs, inputs)
    except ValueError as exc:
        return _err("invalid_inputs", str(exc))

    # Prepare workflow
    prepared = copy.deepcopy(workflow)
    try:
        await _inject_inputs(prepared, meta_inputs, inputs)
    except ValueError as exc:
        return _err("validation", str(exc))
    except httpx.TransportError:
        return _trans(
            "unreachable",
            f"Cannot upload image to ComfyUI at {COMFYUI_URL}",
        )
    except httpx.HTTPStatusError as exc:
        return _trans(
            "unreachable",
            f"ComfyUI image upload returned HTTP {exc.response.status_code}",
        )
    _apply_patches(prepared, patches)
    _randomize_seeds(prepared, _injected_fields(meta_inputs, inputs))
    _inject_resolution(prepared, meta, aspect_ratio)

    payload: dict = {"prompt": prepared}
    if partner_nodes:
        payload["extra_data"] = {"api_key_comfy_org": api_key}

    # Submit to ComfyUI
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{COMFYUI_URL}/prompt",
                json=payload,
            )
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code >= 500:
            return _trans(
                "unreachable",
                f"ComfyUI returned {exc.response.status_code} at {COMFYUI_URL}",
            )
        return _rejection_error(exc.response, prepared)
    except httpx.TransportError:
        return _trans("unreachable", f"Cannot connect to ComfyUI at {COMFYUI_URL}")

    try:
        data = response.json()
    except (json.JSONDecodeError, ValueError):
        return _err("invalid_workflow", "ComfyUI returned a non-JSON response")

    prompt_id = data.get("prompt_id")
    if prompt_id is None:
        return _err(
            "invalid_workflow",
            f"ComfyUI response missing prompt_id: {str(data)[:200]}",
        )
    # Effective values only: the full graph is recoverable from the saved PNG
    # and would bloat every normal queue_prompt response.
    return {"status": "success", "prompt_id": prompt_id, **_provenance(prepared)}


def _format_node_refusal(detail: object) -> str | None:
    """Format a ComfyUI ``execution_error`` payload that names the failing node.

    Returns ``"Job failed in node #N (Class): ExcType: <message>"`` with the
    node's full ``exception_message``, untruncated, so a pack's ``Fix:`` hint
    survives. Returns ``None`` for payloads without an ``exception_message``.
    """
    if not isinstance(detail, dict):
        return None
    message = detail.get("exception_message")
    if not isinstance(message, str):
        return None
    where = "Job failed"
    node_id = detail.get("node_id")
    if node_id not in (None, ""):
        where += f" in node #{node_id}"
    node_type = detail.get("node_type")
    if isinstance(node_type, str) and node_type:
        where += f" ({node_type})"
    exception_type = detail.get("exception_type")
    parts = [p for p in (exception_type if isinstance(exception_type, str) else "", message.strip()) if p]
    return ": ".join([where, *parts])


async def _fetch_job_status(prompt_id: str) -> dict:
    """Fetch job status from ComfyUI history API.

    Returns:
        {"state": "pending"} if prompt_id not in history
        {"state": "running"} if job is in history but not completed
        {"state": "completed", "outputs": {...}} if job finished successfully
        {"state": "failed", "error": "..."} if job failed; ``"final": True``
            is added when any node exception (such as a pack refusing its
            input) carries an ``exception_message``: a failed history entry
            does not change on a later poll, so batch polling reports it at once
    """
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(f"{COMFYUI_URL}/history/{prompt_id}")
        response.raise_for_status()

    try:
        data = response.json()
    except (json.JSONDecodeError, ValueError):
        return {"state": "failed", "error": "ComfyUI returned non-JSON response from /history"}

    if prompt_id not in data:
        return {"state": "pending"}

    job_data = data[prompt_id]
    status_info = job_data.get("status", {})
    status_str = status_info.get("status_str", "")
    completed = status_info.get("completed", False)

    if status_str == "error":
        messages = status_info.get("messages", [])
        error_msg = "Job failed in ComfyUI"
        for msg in messages:
            if isinstance(msg, list) and len(msg) >= 2 and msg[0] == "execution_error":
                refusal = _format_node_refusal(msg[1])
                if refusal is not None:
                    return {"state": "failed", "error": refusal, "final": True}
                error_detail = msg[1] if isinstance(msg[1], str) else str(msg[1])
                error_msg = f"Job failed: {error_detail[:500]}"
                break
        return {"state": "failed", "error": error_msg}

    if completed and status_str == "success":
        outputs = job_data.get("outputs", {})
        return {"state": "completed", "outputs": outputs}

    return {"state": "running"}


def _format_result(prompt_id: str, result: dict) -> dict:
    """Convert internal status to MCP tool response format."""
    state = result["state"]

    if state == "completed":
        return {
            "status": "completed",
            "prompt_id": prompt_id,
            "outputs": result.get("outputs", {}),
        }

    if state == "failed":
        error_msg = result.get("error", "Job failed in ComfyUI")
        return _err("generation_failed", error_msg)

    # pending or running
    return {"status": state, "prompt_id": prompt_id}


async def check_job(prompt_id: str, wait: int = 0) -> dict:
    """Check job status, optionally polling until completion or timeout."""
    effective_wait = min(wait, MAX_POLL_DURATION)  # Cap at 45s

    try:
        result = await _fetch_job_status(prompt_id)
    except httpx.HTTPStatusError as exc:
        return _trans("unreachable", f"ComfyUI returned HTTP {exc.response.status_code}")
    except httpx.TransportError:
        return _trans("unreachable", f"Cannot connect to ComfyUI at {COMFYUI_URL}")

    # Non-blocking check or terminal state
    if effective_wait <= 0 or result["state"] in ("completed", "failed"):
        return _format_result(prompt_id, result)

    # Polling loop
    elapsed = 0.0
    while elapsed < effective_wait:
        await asyncio.sleep(DEFAULT_POLL_INTERVAL)
        elapsed += DEFAULT_POLL_INTERVAL

        try:
            result = await _fetch_job_status(prompt_id)
        except httpx.HTTPStatusError as exc:
            return _trans("unreachable", f"ComfyUI returned HTTP {exc.response.status_code}")
        except httpx.TransportError:
            return _trans("unreachable", f"Cannot connect to ComfyUI at {COMFYUI_URL}")

        if result["state"] in ("completed", "failed"):
            return _format_result(prompt_id, result)

    # Timeout reached, still running/pending
    return _format_result(prompt_id, result)


async def check_next_job(prompt_ids: list[str], wait: int = 0) -> dict:
    """Poll multiple jobs, return all that complete/fail within the wait window."""
    if not prompt_ids:
        return _err("invalid_inputs", "prompt_ids list is empty")

    effective_wait = min(wait, MAX_POLL_DURATION)
    remaining = list(dict.fromkeys(prompt_ids))  # deduplicate, preserve order
    failure_counts: dict[str, int] = {}
    completed: list[dict] = []
    failed: list[dict] = []

    async def _poll_cycle():
        """Poll all remaining IDs, collect completed/failed."""
        still_remaining = []
        for pid in list(remaining):
            try:
                result = await _fetch_job_status(pid)
            except httpx.HTTPStatusError as exc:
                still_remaining.append(pid)
                return _trans("unreachable", f"ComfyUI returned HTTP {exc.response.status_code}")
            except httpx.TransportError:
                still_remaining.append(pid)
                return _trans("unreachable", f"Cannot connect to ComfyUI at {COMFYUI_URL}")

            if result["state"] == "completed":
                completed.append(
                    {
                        "prompt_id": pid,
                        "outputs": result.get("outputs", {}),
                    }
                )
            elif result["state"] == "failed":
                failure_counts[pid] = failure_counts.get(pid, 0) + 1
                # Any node exception (such as a pack refusing its input) is
                # final: a failed history entry does not change on a later poll.
                if result.get("final") or failure_counts[pid] >= MAX_FAILURE_RETRIES:
                    failed.append(
                        {
                            "prompt_id": pid,
                            "error": result.get("error", "Job failed in ComfyUI"),
                            "error_type": "generation_failed",
                            "retry_suggested": False,
                        }
                    )
                else:
                    still_remaining.append(pid)
            else:
                still_remaining.append(pid)
        remaining.clear()
        remaining.extend(still_remaining)
        return None  # no error

    # Initial poll
    err = await _poll_cycle()
    if err is not None:
        return err

    if completed or failed or effective_wait <= 0:
        return _build_batch_result(completed, failed, remaining)

    # Polling loop — use wall clock to avoid overshoot from slow cycles
    deadline = time.monotonic() + effective_wait
    while time.monotonic() < deadline:
        await asyncio.sleep(DEFAULT_POLL_INTERVAL)

        err = await _poll_cycle()
        if err is not None:
            return err

        if completed or failed:
            return _build_batch_result(completed, failed, remaining)

    # Timeout — nothing resolved
    return {
        "status": "waiting",
        "completed": [],
        "failed": [],
        "remaining": list(remaining),
    }


def _build_batch_result(completed: list[dict], failed: list[dict], remaining: list[str]) -> dict:
    """Build the response dict for check_next_job."""
    return {
        "status": "completed",
        "completed": completed,
        "failed": failed,
        "remaining": list(remaining),
    }


async def get_image(prompt_id: str, *, include_base64: bool = False) -> dict | list:
    """Retrieve completed image, save to output directory, return absolute path."""
    # 1. Check job status
    try:
        result = await _fetch_job_status(prompt_id)
    except httpx.HTTPStatusError as exc:
        return _trans("unreachable", f"ComfyUI returned HTTP {exc.response.status_code}")
    except httpx.TransportError:
        return _trans("unreachable", f"Cannot connect to ComfyUI at {COMFYUI_URL}")

    state = result["state"]

    if state == "pending":
        return _err("invalid_inputs", f"Job {prompt_id} is still pending (queued, not started)")
    if state == "running":
        return _err(
            "invalid_inputs",
            f"Job {prompt_id} is still running. Call check_job with wait to poll for completion first.",
        )
    if state == "failed":
        error_msg = result.get("error", "Job failed in ComfyUI")
        return _err("generation_failed", error_msg)

    # state == "completed"
    outputs = result.get("outputs", {})

    # 2. Find the first saved file in outputs (image, 3D mesh, video, audio)
    filename, subfolder = _first_output_file(outputs)

    if not filename:
        return _err("completed_no_output", f"Job {prompt_id} completed but produced no output files")

    # 3. Sanitize filename (FR21)
    safe_filename = os.path.basename(filename)
    if not safe_filename or safe_filename in (".", ".."):
        return _err("completed_no_output", f"Job {prompt_id} produced an invalid filename")

    # 4. Fetch image bytes from ComfyUI
    params = {"filename": filename, "type": "output"}
    if subfolder:
        params["subfolder"] = subfolder

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(f"{COMFYUI_URL}/view", params=params)
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        return _trans("unreachable", f"ComfyUI returned HTTP {exc.response.status_code} fetching image")
    except httpx.TransportError:
        return _trans("unreachable", f"Cannot connect to ComfyUI at {COMFYUI_URL}")

    image_bytes = response.content

    # 5. Save to date-organized output directory
    date_str = date.today().isoformat()  # YYYY-MM-DD
    date_dir = os.path.join(OUTPUT_DIR, date_str)

    try:
        os.makedirs(date_dir, exist_ok=True)
    except OSError as exc:
        return _trans("storage_error", f"Cannot create output directory '{date_dir}': {exc}")

    output_path = os.path.join(date_dir, safe_filename)
    if os.path.exists(output_path):
        stem, ext = os.path.splitext(safe_filename)
        for counter in range(1, 1000):
            candidate = os.path.join(date_dir, f"{stem}_{counter:03d}{ext}")
            if not os.path.exists(candidate):
                output_path = candidate
                break
    try:
        await asyncio.to_thread(Path(output_path).write_bytes, image_bytes)
    except OSError as exc:
        return _trans("storage_error", f"Cannot write image to '{output_path}': {exc}")

    abs_path = os.path.abspath(output_path)
    logger.info("Image saved: %s", abs_path)

    result = {
        "status": "success",
        "file_path": abs_path,
        "prompt_id": prompt_id,
    }

    # Generate thumbnail for inline display via data URI
    if include_base64 and _is_thumbnailable(safe_filename):
        try:
            result["thumbnail_base64"] = generate_thumbnail(image_bytes)
        except Exception:
            logger.warning("Thumbnail generation failed for %s", abs_path, exc_info=True)

    return result


class LocalBackend(Backend):
    """Backend that talks to a local ComfyUI instance over HTTP.

    Introduced alongside the module-level orchestration functions; Story 6.2
    will rewire the tool handlers to route through this class. Each method is
    a thin wrapper around the existing primitives — no new behavior.
    """

    name = "local"

    async def submit(self, workflow: dict) -> dict:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{COMFYUI_URL}/prompt",
                    json={"prompt": workflow},
                )
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code >= 500:
                return _trans(
                    "unreachable",
                    f"ComfyUI returned {exc.response.status_code} at {COMFYUI_URL}",
                )
            return _rejection_error(exc.response, workflow)
        except httpx.TransportError:
            return _trans("unreachable", f"Cannot connect to ComfyUI at {COMFYUI_URL}")

        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError):
            return _err("invalid_workflow", "ComfyUI returned a non-JSON response")

        prompt_id = data.get("prompt_id")
        if prompt_id is None:
            return _err(
                "invalid_workflow",
                f"ComfyUI response missing prompt_id: {str(data)[:200]}",
            )
        # ``workflow`` is the prepared graph this method just POSTed.
        return {"status": "success", "prompt_id": prompt_id, **_provenance(workflow)}

    async def status(self, prompt_id: str) -> dict:
        return await _fetch_job_status(prompt_id)

    async def history(self, prompt_id: str) -> dict:
        result = await _fetch_job_status(prompt_id)
        if result.get("state") == "completed":
            return result.get("outputs", {})
        return {}

    async def view(self, filename: str, subfolder: str = "", file_type: str = "output") -> bytes:
        # Strip path components before forwarding to ComfyUI — mirrors get_image's
        # sanitization (FR21). Prevents a malicious filename with embedded path
        # traversal from reaching ComfyUI's filesystem.
        safe_filename = Path(filename).name
        if not safe_filename or safe_filename in (".", ".."):
            raise ValueError(f"Invalid filename: {filename!r}")
        params: dict[str, str] = {"filename": safe_filename, "type": file_type}
        if subfolder:
            params["subfolder"] = subfolder
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(f"{COMFYUI_URL}/view", params=params)
            response.raise_for_status()
        return response.content

    async def upload_asset(self, file_path: str) -> str:
        return await _upload_image(file_path)
