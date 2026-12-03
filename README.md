# Left on Read

A local desktop tool for reviewing and editing chat-format fine-tuning datasets,
so you don't have to scroll through 20k+ lines of JSON.

> **Status:** Review mode is done and has been tested on Windows 11 and Fedora:
> keep / archive / skip, review queues, archive reasons, editing turns, undo and
> clean export. Finder (search, replace, tags, statistics) is a placeholder that
> arrives in the next phases.
>
> **New here? Read the [user guide](docs/user-guide.md).** The app is
> keyboard-first, and the guide walks through a full session and lists every shortcut.

## Principles

- **Fully local.** No cloud APIs, no telemetry.
- **Same shape in, same shape out.** The tool is an editor, not a converter.
  An unedited import → export reproduces the source file byte for byte.
- **The source file is never modified.** Edits, keep/archive decisions and
  tags live in a `.dsproj` project file (SQLite). Exports are always clean.

## Supported dataset schemas

| Schema | Container | List key | Message fields | Roles |
|---|---|---|---|---|
| Unsloth role/content | JSON array or JSONL | `conversations` | `role` / `content` | system / user / assistant |
| OpenAI messages | JSON array or JSONL | `messages` | `role` / `content` | system / user / assistant |
| ShareGPT | JSON array or JSONL | `conversations` | `from` / `value` | system / human / gpt |

Invented example files for each are in [`samples/`](samples/).

## Usage

Requires [uv](https://docs.astral.sh/uv/) (Python 3.11+ is installed automatically).

```sh
uv sync
uv run leftonread                              # start the app
uv run leftonread check path/to/dataset.json   # command-line check
```

The UI is Qt Quick (QML) via PySide6. See the [user guide](docs/user-guide.md) for how to use it. `check` reports the detected schema and formatting, lists validation warnings,
and verifies that import → export reproduces the file exactly.

## Development

```sh
uv run pytest                                  # all tests
uv run pytest tests/test_io.py -k sharegpt     # a subset
```

To check your own datasets without committing them, list them in
`LEFTONREAD_ROUNDTRIP_FILES`, separated by `;` on Windows or `:` elsewhere:

```sh
LEFTONREAD_ROUNDTRIP_FILES=/path/to/a.json uv run pytest tests/test_io.py
```

## License

MIT. See [LICENSE](LICENSE).
