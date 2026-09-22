#!/usr/bin/env -S uv run --script

# /// script
# requires-python = ">=3.14,<3.15"
# dependencies = [
#   "google-genai>=1.0",
#   "pillow>=10",
#   "python-decouple>=3.8",
# ]
# [tool.uv]
# exclude-newer = "2026-09-30T00:00:00Z"
# ///

# pyright: reportMissingImports=false

"""
Direct Gemini API wrapper for nano banana / nano banana pro image generation
and editing.

Replaces the Gemini CLI's nanobanana extension, whose /generate and /edit
slash commands only accept a single input image and can't batch or chain
prompts. This script calls the Gemini API directly, so a job can pass
multiple reference images in one call, and a batch manifest can chain jobs
(e.g. generate an idle sprite, then feed that exact output back in to derive
firing/damaged/destroyed states) instead of retyping gemini CLI invocations.

Usage:
    uv run scripts/nb.py generate "prompt text" -o sprite.png
    uv run scripts/nb.py generate "prompt" -o x.png --ref img/map.jpg
    uv run scripts/nb.py batch manifest.json

Output defaults to .nano_banana/ (gitignored scratch dir) unless -o/--out-dir
is given an absolute path or one with its own directory component.

Set NANO_BANANA_MODEL and GEMINI_API_KEY via, in order of precedence: a
./.env in the current directory, ~/.config/nb/.env, or the shell
environment. Switch NANO_BANANA_MODEL between gemini-3-pro-image-preview
(nano banana pro, higher quality/cost) and gemini-2.5-flash-image (nano
banana, cheaper/faster). --model on either subcommand overrides it for a
single call.

Manifest format (JSON array, jobs run in order):
    [
      {"name": "blue_outer_idle", "prompt": "...", "images": ["img/map.jpg"]},
      {"name": "blue_outer_firing", "prompt": "...", "images": ["blue_outer_idle"]}
    ]

An entry in "images" that matches an earlier job's "name" resolves to that
job's output file; anything else is treated as a filesystem path.
"""

import argparse
import json
import time
from decouple import Config, RepositoryEnv
from google import genai
from pathlib import Path
from PIL import Image

DEFAULT_OUTPUT_DIR = Path.cwd() / ".nano_banana"
# gemini-2.5-flash-image intermittently returns FinishReason.IMAGE_RECITATION
# (content=None) on tileable-texture-style prompts -- observed ~40-50% per-call
# failure rate but *not* deterministic per identical prompt (same prompt both
# succeeds and fails across calls in one run), so retrying is a valid fix; 3
# attempts wasn't enough headroom and produced two back-to-back 3/3 failures.
MAX_ATTEMPTS = 6


def load_config():
    env_file = Path.cwd() / ".env"
    if not env_file.exists():
        env_file = Path.home() / ".config" / "nb" / ".env"

    if env_file.exists():
        return Config(RepositoryEnv(env_file))
    from decouple import config as default_config

    return default_config


CONFIG = load_config()
DEFAULT_MODEL = CONFIG("NANO_BANANA_MODEL", default="gemini-3-pro-image-preview")


def resolve_output(path_str: str) -> Path:
    """A bare filename (no directory component) resolves under
    DEFAULT_OUTPUT_DIR; anything with its own path (relative or absolute) is
    honored as given."""
    path = Path(path_str)
    return DEFAULT_OUTPUT_DIR / path if path.parent == Path(".") else path


def get_client() -> genai.Client:
    api_key = CONFIG("GEMINI_API_KEY", default=None)
    if not api_key:
        raise SystemExit("GEMINI_API_KEY not set (check ./.env, ~/.config/nb/.env, or your shell environment)")
    return genai.Client(api_key=api_key)


def call_gemini(client: genai.Client, prompt: str, model: str, ref_images: list[Path]) -> list[bytes]:
    contents = [prompt] + [Image.open(p) for p in ref_images]

    images: list[bytes] = []
    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.models.generate_content(model=model, contents=contents)
            # An occasional response comes back with candidates[0].content == None
            # (empty/blocked candidate) instead of raising -- treat that the same
            # as a transient failure and retry rather than crashing on the
            # downstream .parts access.
            content = response.candidates[0].content if response.candidates else None
            images = [part.inline_data.data for part in content.parts if part.inline_data is not None] if content else []
            if images:
                break
        except Exception as e:
            last_error = e
        if attempt < MAX_ATTEMPTS:
            time.sleep(2 * attempt)

    if not images:
        if last_error is not None:
            raise last_error
        raise RuntimeError(f"no image returned for prompt: {prompt!r}")
    return images


def run_job(client: genai.Client, name: str, prompt: str, refs: list[Path], out_dir: Path, model: str) -> Path:
    images = call_gemini(client, prompt, model, refs)
    out_path = out_dir / f"{name}.png"
    out_path.write_bytes(images[0])
    print(f"{name}: -> {out_path}")
    return out_path


def cmd_generate(args: argparse.Namespace) -> None:
    client = get_client()
    out_path = resolve_output(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    refs = [Path(r) for r in args.ref]
    images = call_gemini(client, args.prompt, args.model, refs)
    out_path.write_bytes(images[0])
    print(f"-> {out_path}")


def cmd_batch(args: argparse.Namespace) -> None:
    client = get_client()
    out_dir = Path(args.out_dir) if args.out_dir else DEFAULT_OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = json.loads(Path(args.manifest).read_text())

    resolved: dict[str, Path] = {}
    for job in jobs:
        refs = [resolved.get(r, Path(r)) for r in job.get("images", [])]
        out_path = run_job(client, job["name"], job["prompt"], refs, out_dir, args.model)
        resolved[job["name"]] = out_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="generate or edit a single image")
    gen.add_argument("prompt")
    gen.add_argument("-o", "--output", required=True, help=f"bare filename -> {DEFAULT_OUTPUT_DIR}/, or a path")
    gen.add_argument("--ref", nargs="*", default=[], help="reference/input image path(s)")
    gen.add_argument("--model", default=DEFAULT_MODEL)
    gen.set_defaults(func=cmd_generate)

    batch = sub.add_parser("batch", help="run a JSON manifest of jobs sequentially")
    batch.add_argument("manifest", help="JSON file, see module docstring for format")
    batch.add_argument("--out-dir", default=None, help=f"default: {DEFAULT_OUTPUT_DIR}")
    batch.add_argument("--model", default=DEFAULT_MODEL)
    batch.set_defaults(func=cmd_batch)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
