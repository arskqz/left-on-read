# Left on Read: user guide

Left on Read is a keyboard-first tool. Nearly everything has a key, and once you
know a dozen of them a review pass goes quickly. This guide follows the same
order as a real session: import, review, edit, export.

> Finder (search, replace, tags, statistics) is a placeholder until Phase 3. The
> buttons are there, but they are disabled.

## 1. Concepts

| Term | Meaning |
|---|---|
| **Source dataset** | Your `.json` / `.jsonl` file. It is **never modified**. Left on Read only reads it. |
| **Project** (`.dsproj`) | A single file that holds a copy of the conversations plus your work: edits, keep/archive decisions, archive reasons and undo history. |
| **Autosave** | Every decision and edit is written to the project immediately. There is no Save command. Close the app whenever you like, and it reopens at the same conversation. |
| **Undo** | `Ctrl+Z` steps back through your changes, even after a restart. It has two scopes, so a stray press never reverts work you didn't mean to touch. **Outside edit mode** it undoes review actions (keep, archive, archive reason, New) and **stops at an edit**: a note tells you which conversation the edit is in. To undo that edit, open the conversation, press `E`, then `Ctrl+Z`. **In edit mode** it undoes only the open conversation's edits. A short note at the top of the conversation also appears when an undo restores a deleted turn, removes an added turn or removes a new conversation. |
| **Export** | Writes a new dataset from the project, in **the same schema and formatting as the source**. Exports are always clean: no status, tags or reasons. |

Supported schemas: Unsloth role/content, OpenAI `messages`, and ShareGPT
`from`/`value` (JSON array or JSONL). See the README for details.

## 2. Start a project

1. **Create new** (`Ctrl+N`) on the start screen, or *File → New project from dataset…*.
2. Pick the dataset, then choose where to save the `.dsproj`. The default is next to the dataset.
3. If the schema can't be detected (for example, an empty file or mixed keys), a
   dialog asks you to pick one.
4. If the file's exact formatting (indent, separators, line endings) can't be
   reproduced, you get a note. Exports will still contain the same data, but
   whitespace may differ from the source.

Reopen projects from **Recent projects** in the start screen sidebar, or with
*Open file* (`Ctrl+O`). The × next to an entry removes it from the list; the file
itself is not touched.

## 3. Review screen

```
┌ Conversations ┐ ┌──── conversation ────┐ ┌ 12 / 100 ┐
│ queue ▾       │ │ SYSTEM ▸ show        │ │ reviewed │
│ • #1 preview  │ │ USER  …              │ │ stats    │
│ • #2 preview  │ │ ASSISTANT …          │ │ warnings │
└───────────────┘ └──────────────────────┘ └──────────┘
      [Edit] [Keep] [Archive] [Skip] [Tag] [New] [Controls]
```

- **Left:** the review queue and its conversations. The coloured dot shows the
  status: green = kept, red = archived, grey = unreviewed.
- **Middle:** the current conversation. The system prompt is collapsed; click
  *▸ show* to expand it.
- **Right:** the progress counter, the conversation's stats (turns, words,
  characters, words per role) and validation **warnings**. Warnings never block
  you, because some datasets break the rules on purpose.
- **Controls** in the action bar shows the shortcut list inside the app.
- `Ctrl+B` hides or shows the sidebar. `Ctrl+1` / `Ctrl+2` switch between Review and Finder.

### Queues

The dropdown above the list picks what you work through:

| Queue | Shows | Keep / Archive / Skip jumps to the next… |
|---|---|---|
| All conversations | everything | unreviewed |
| Unreviewed | not decided yet | unreviewed |
| Kept | kept ones | kept (for a second pass) |
| Archived (re-review) | archived ones | archived |

The list doesn't change while you work through it, so a conversation doesn't
vanish the moment you decide on it. To refresh the list, pick the same queue again.

### Deciding

| Key | Action |
|---|---|
| `→` or `K` | **Keep**, then go to the next one |
| `←` or `A` | **Archive**, then go to the next one. Archived conversations are not deleted |
| `S` | **Skip**: leave it unreviewed and go to the next one |
| `↑` / `↓` | Previous / next conversation in the list |

**Archive reason:** right after an archive, a small toast asks *"Archived. Why?"*
Press `1` repetitive, `2` out of character, `3` broken or `4` other, or `Esc` for
no reason. It closes by itself after a few seconds. Reasons stay in the project
and are never exported.

## 4. Editing

Press `E` (or `Ctrl+E`, or the **Edit** button) to edit the current conversation.
The pane gets a highlighted border, and the cursor goes to the first visible turn.
Text is saved when you leave a turn or stop editing.

| Key | Action |
|---|---|
| `Tab` / `Shift+Tab` | Next / previous turn |
| `↑` / `↓` on the first / last line | Move into the previous / next turn |
| `Enter` | Line break inside the turn |
| `Shift+Enter` | **Add the next turn below** (user ↔ assistant alternate) and jump into it. `Ctrl+Enter` works too |
| `Ctrl+D` | Delete the current turn |
| `Alt+↑` / `Alt+↓` | Move the current turn up / down |
| `Ctrl+E` | Stop editing (saves) |
| `Ctrl+Z` | Undo the last **edit of this conversation**: a deleted, added or moved turn, or saved text. Works inside a text field too. Review decisions (keep / archive) are not undone while editing |

While you are editing, the review keys (K, A, S, N, arrows) are off, so you can type freely.

Roles are fixed labels. To change a turn's role, add a new turn with the right
role, then delete the old one. To add a system turn, use *+ system* at the bottom
of the conversation while editing. Turns that are not plain text (for example,
structured content) are shown read-only.

**New conversation:** `N` (or **New**) adds a blank conversation with one empty
user turn at the end of the list and opens it for editing. `Ctrl+Z` removes it again.

## 5. Export

*File → Export all… / Export kept… / Export archived…* writes a new file:

- in the same schema and formatting as the source (byte-identical if you changed nothing);
- without any project-only data (status, reasons, tags);
- never over the source file. Pick a new name.

A common workflow: review everything, then export **kept** as your training set
and **archived** as a record of what was removed.

## 6. Appearance

*View → Appearance*:

- **Background colour…**: a solid colour. Picking one turns off the backdrop.
- **Backdrop**: an image behind the panels, darkened slightly so text stays
  readable. *Open backdrops folder*, drop `.png` / `.jpg` / `.webp` files in it,
  then *Reload backdrops*. While a backdrop is active, the background colour isn't used.
- **Highlight colour…**: the accent used for selections, buttons and the assistant label.
- **Reset to defaults**.

The background is either a colour or a backdrop, never both.

## 7. Command-line check

```sh
uv run leftonread check path/to/dataset.json
```

This prints the detected schema and formatting, the conversation count and the
validation warnings, and verifies that import → export reproduces the file
byte for byte. Exit codes: 0 = identical, 2 = it differs, 1 = it couldn't be read.

## 8. Troubleshooting

| Symptom | What it means |
|---|---|
| "Choose the dataset schema" dialog | Detection was unsure. Pick the schema that matches your file's keys. |
| "Formatting could not be reproduced exactly" | Data is safe; only whitespace in exports may differ from the source. |
| A recent project is greyed out | The file was moved or deleted. Remove it from the list with ×. |
| ⚠ warnings on a conversation | Validation only, e.g. *Two user messages in a row*, *Last message is not from the assistant*, *Content is empty*. Fix them or ignore them. |

## All shortcuts

| Where | Key | Action |
|---|---|---|
| Anywhere | `Ctrl+N` / `Ctrl+O` | New project / open project |
| | `Ctrl+Z` | Undo: review actions outside edit mode, this conversation's edits inside it |
| | `Ctrl+1` / `Ctrl+2` | Review / Finder |
| | `Ctrl+B` | Toggle sidebar |
| | `Ctrl+Q` (Linux) | Quit; on Windows use *File → Quit* or close the window |
| Reviewing | `→` `K` / `←` `A` / `S` | Keep / Archive / Skip |
| | `↑` / `↓` | Previous / next conversation |
| | `N` | New conversation |
| | `E` or `Ctrl+E` | Start editing |
| After archiving | `1`–`4`, `Esc` | Archive reason, or none |
| Editing | `Tab` / `Shift+Tab`, `↑` `↓` at the edges | Move between turns |
| | `Shift+Enter` (or `Ctrl+Enter`) | Add the next turn below |
| | `Ctrl+D` | Delete turn |
| | `Alt+↑` / `Alt+↓` | Move turn |
| | `Ctrl+Z` | Undo this conversation's last edit (whole turns, not single characters) |
| | `Ctrl+E` | Stop editing |
