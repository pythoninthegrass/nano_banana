# nano_banana

Thin Gemini wrapper to generate images with current models

## Minimum Requirements

* [uv](https://docs.astral.sh/uv/)

## Recommended Requirements

* [mise](https://mise.jdx.dev/)

## Quickstart

```bash
uv run nb.py <subcommand> <arg>
```

## Install

```bash
ln -s $(pwd)/nb.py ~/.local/bin/nb
nb <subcommand> <arg>
```

## Configuration

`GEMINI_API_KEY` (required) and `NANO_BANANA_MODEL` (optional) resolve in this order: a `.env` in the current directory, then `~/.config/nb/.env`, then the shell environment.

```bash
mkdir -p ~/.config/nb
cat > ~/.config/nb/.env <<'EOF'
GEMINI_API_KEY=your-api-key-here
NANO_BANANA_MODEL=gemini-3-pro-image-preview
EOF
```

`NANO_BANANA_MODEL` switches the default between `gemini-3-pro-image-preview` (nano banana pro, higher quality/cost, better multi-image handling) and `gemini-2.5-flash-image` (nano banana, cheaper/faster). `--model` overrides it for a single call.

## Examples

Generate a single image from an inline prompt:

```bash
nb generate "a red mushroom on a white background" -o mushroom.png
```

Edit/extend an image using one or more reference images:

```bash
nb generate "redraw this character mid-jump, same art style and background" \
    -o jump.png --ref idle.png
```

Override the model for one call:

```bash
nb generate "a tileable 16-bit grass texture" -o grass.png --model gemini-2.5-flash-image
```

Run a batch manifest (a JSON array of jobs, executed in order):

```bash
nb batch manifest.json --out-dir ./out
```

```json
[
  {"name": "idle", "prompt": "an NES-style pixel art character, idle pose, green background", "images": []},
  {"name": "walk", "prompt": "same character, mid-stride walking pose, same style and background", "images": ["idle"]}
]
```

An entry in a job's `"images"` that matches an earlier job's `"name"` resolves to that job's output file, so later jobs can chain off an exact prior result instead of drifting from a fresh generation.

A bare filename passed to `-o`/`--out-dir` resolves under `./.nano_banana/`; give it a path with its own directory component (relative or absolute) to write elsewhere.
