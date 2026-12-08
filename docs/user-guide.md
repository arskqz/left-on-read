# Left on Read: user guide

Left on Read is a keyboard-first tool. Nearly everything has a key, and once you
know a dozen of them a review pass goes quickly. This guide follows the same
order as a real session: import, review, edit, export.

> Tags, search and replace, the project system prompt and filtered export work now.
> Word statistics arrive in a later update.

## 1. Concepts

| Term | Meaning |
|---|---|
| **Source dataset** | Your `.json` / `.jsonl` file. It is **never modified**. Left on Read only reads it. |
| **Project** (`.dsproj`) | A single file that holds a copy of the conversations plus your work: edits, keep/archive decisions, archive reasons and undo history. |
| **Autosave** | Every decision and edit is written to the project immediately. There is no Save command. Close the app whenever you like, and it reopens at the same conversation. |
| **Undo** | `Ctrl+Z` steps back through your changes, even after a restart. There is one history, but each place only undoes its own kind of change, so a stray press never reverts work you didn't mean to touch. **Review** undoes review actions (keep, archive, archive reason, tags, New). **Edit mode** undoes only the open conversation's edits. **Finder** (and **Settings**) undo bulk changes (tag all, tag rename, merge or delete, keep / archive all, replace, system prompt *Apply to all*). When the next step belongs elsewhere, `Ctrl+Z` stops and a note says where to go, e.g. *"Next undo is an edit in #12: open it and press E, then Ctrl+Z"*. A note also appears when an undo restores a deleted turn, removes an added turn or a new conversation, or reverts a bulk change. |
| **Tags** | Free-text labels on conversations (`night`, `fix-later`, …) for your own workflow. Case doesn't matter: `Night` and `night` are the same tag. They are never exported. |
| **Export** | Writes a new dataset from the project, in **the same schema and formatting as the source**. Exports are always clean: no status, tags or reasons. |
| **Project system prompt** | An optional prompt that every conversation should start with. Set it in *Settings → Project*. |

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
- `Ctrl+B` hides or shows the sidebar. `Ctrl+1` / `Ctrl+2` / `Ctrl+3` switch between Review, Finder and Settings.

### Queues

The dropdown above the list picks what you work through:

| Queue | Shows | Keep / Archive / Skip jumps to the next… |
|---|---|---|
| All conversations | everything | unreviewed |
| Unreviewed | not decided yet | unreviewed |
| Kept | kept ones | kept (for a second pass) |
| Archived (re-review) | archived ones | archived |
| *Tags: …* (from Finder) | the conversations you picked in Finder | unreviewed |

The last entry appears once you use **Review these** in Finder (see §5). It is a
snapshot: it keeps the same conversations until you make a new one, and it
survives closing the app.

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

### Tags

Press `T` (or **Tag**) to open the tags of the current conversation:

- Type a name and press `Enter` to add it. Existing tags are suggested: `Tab`
  completes the first suggestion, and `↑` / `↓` pick one.
- Click a tag chip to remove it, or press `Backspace` in the empty field to remove the last one.
- `Esc` closes the popup.

Tags show as small coloured bars under each conversation in the list, and expand
to their names when you hover. `Ctrl+Z` in Review undoes a tag change.

Once a project uses tags, a conversation without any shows **No tags** under
*Warnings* in the stats panel. It's a reminder, and nothing is blocked.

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
of the conversation while editing: it always goes **at the top**, is shown expanded,
and is filled with the project system prompt (or, if none is set, the most common
system prompt in your data). *+ system* is only offered while the conversation has
no leading system turn. Turns that are not plain text (for example, structured
content) are shown read-only.

**New conversation:** `N` (or **New**) adds a blank conversation with one empty
user turn at the end of the list and opens it for editing. While the project
system prompt is on, it starts with that prompt. `Ctrl+Z` removes it again.

## 5. Finder

Finder (`Ctrl+2`, `Ctrl+F` to jump straight into search, `Ctrl+H` for replace)
is for working on **sets** of conversations:

- **Left:** the same conversation list as in Review.
- **Centre:** the tools. You build a set there and act on it.
- **Right:** information only: dataset counts, the number of tags, and the search
  index status.

### Build a set

The set is what matches **all** of these at once:

| Field | What it does |
|---|---|
| **Search** | Text to find. Results update as you type. By default it ignores case and also finds the text inside longer words (`night` finds *tonight*). |
| `Aa` / `\b` / `.*` | Match case / whole words only / regular expression. A broken regex shows a warning instead of results. |
| **In** user / assistant / system | Which turns to search. System turns are off by default because the system prompt is usually the same everywhere. |
| Status | All, unreviewed, kept or archived. |
| **Tags** | A tag filter (see below). Clicking a tag in the tag column puts it here. |

With search text, the results list has **one row per match**, with the matched text
highlighted. Each row starts with a status dot and the conversation number, then
its tags as colour dots. Hover over the dots to see the tag names. The count reads *37 matches in 12 conversations*. With no search text,
the list has one row per conversation. At most 1000 rows are shown, but the
counts are always complete.

**Tag filter:**

| Filter | Matches |
|---|---|
| `night` | conversations tagged *night* |
| `night AND NOT fix-later` | *night*, but not *fix-later* |
| `night fix-later` | both (a space means AND) |
| `night OR evening` | either |
| `(night OR evening) AND NOT done` | parentheses group |
| `"calendar gag"` | a tag with spaces (use quotes) |

### Look at the results

Click a result (or press `↓` / `Enter` in a field to move into the list, then
`↑` / `↓`) to **preview** its conversation below the list, with every match
marked. `Enter` or a double-click **opens it in Review**. If the current queue
doesn't contain it, the queue switches to *All*. `Esc` goes back to the search field.

### Act on the set

| Button | Does |
|---|---|
| **Review these** | Turns the set into a review queue ("Search: … · Tags: …") and switches to Review. |
| **Tag all…** | Adds a tag to every conversation in the set. |
| **Keep all… / Archive all…** | Marks the whole set kept or archived. Archive all can also set a reason. Shown **only for a tag set with no search text**: to keep or archive search results, tag them first, then filter by that tag. |

All of these are one step that `Ctrl+Z` **in Finder** undoes.

**Rename, merge or delete a tag:** right-click it in the tag column. Renaming to the
name of another tag **merges** them, and the dialog warns you first. `Ctrl+Z` in
Finder undoes these too.

### Replace

`Ctrl+H` (*Edit → Replace…*, or the `⇄` button next to the search options) adds a
**Replace** row under the search field. If the search is still empty, the cursor
goes to the search field first; press `Ctrl+H` again to jump to the replacement.

- Every match row gets a **checkbox** and shows ~~old~~ → new. The preview marks
  each match the same way.
- Uncheck the matches to leave alone: click the box, or press `Space` on the
  selected row. **All** / **None** check or uncheck every shown match.
- **Replace N…** asks once, then replaces every checked match in the set. It is
  one step that `Ctrl+Z` in Finder undoes.
- Plain search inserts the replacement as typed. With `.*` (regex) on, `\1` and
  `\g<name>` insert groups, as in Python's `re.sub`. A bad group reference shows a
  warning instead of a preview. An empty replacement deletes the match.
- Replace follows the same scope as search: **In** roles, status and tag filter.
  System turns are off by default, so renaming a character doesn't touch the system
  prompt unless you tick *system*.
- Only the first 1000 matches are listed, but **Replace N…** covers every match;
  matches past the list can't be unchecked. Narrow the set first if that matters.

Replace is the one bulk action that works directly on search results (it has its
own per-match preview), so you don't need to tag first.

### Ways to use tags

1. **Review a subset.** Say a fine-tuned character always thinks it's night.
   Search `night`, **Tag all…** `night`, then **Review these** to review only
   those. Keep and archive leave the tag in place. Remove it with `T`
   for one conversation, or with right-click → **Delete** for all of them.
2. **Act on a topic.** Don't want any `love` conversations? Search for them, **Tag
   all…** `love`, clear the search, click the tag, then **Archive all…**.
3. **Notes while reviewing.** Press `T` and add your own tags (`fix-later`,
   `calendar-gag`, …).

## 6. Export

*File → Export…* opens a small dialog:

- **Status:** *Kept* (the default), *Archived* or *All*.
- **Tags:** an optional tag filter, written like Finder's (`night AND NOT fix-later`).
  Leave it empty to export every conversation with that status.
- The dialog shows how many conversations will be written. **Choose file…** then asks
  where to save.

The file is written:

- in the same schema and formatting as the source (byte-identical if you changed nothing);
- without any project-only data (status, reasons, tags);
- never over the source file. Pick a new name.

A common workflow: review everything, then export **kept** as your training set
and **archived** as a record of what was removed. The tag filter exports a subset,
for example only the kept conversations tagged `eval` as a test set.

## 7. Settings

*File → Settings…* (`Ctrl+,`), `Ctrl+3`, or **Settings** in the mode switch. Pick a
section on the left. Settings also opens without a project (App only); **Back**
returns to the start screen.

### Project: system prompt

Most datasets use the same system prompt in every conversation, and it must come
**first**. Here you set it once for the project:

- The editor is **pre-filled** with the most common system prompt in your data
  (marked with a note) until you save one. Nothing is applied until you confirm.
- **Use a project system prompt** (on / off). While on, **New** (`N`) conversations
  start with it. Turning it off changes nothing in your conversations.
- **Save** stores the text in the project without touching any conversation.
  **Revert** drops unsaved changes.
- **Apply to all…** (only while on) shows how many conversations get a new system
  turn and how many have their leading one replaced, then makes the prompt the
  first turn of **every** conversation. It is one undo step: `Ctrl+Z` here or in Finder.
  Other system turns later in a conversation are left alone (validation warns about them).

### App: appearance

- **Background colour**: a solid colour. Picking one turns off the backdrop.
- **Highlight colour**: the accent used for selections, buttons and the assistant label.
- **Backdrop**: an image behind the panels, darkened slightly so text stays
  readable. *Open folder*, drop `.png` / `.jpg` / `.webp` files in it, then
  *Reload*. While a backdrop is active, the background colour isn't used.
- **Reset to defaults**.

The background is either a colour or a backdrop, never both.

## 8. Command-line check

```sh
uv run leftonread check path/to/dataset.json
```

This prints the detected schema and formatting, the conversation count and the
validation warnings, and verifies that import → export reproduces the file
byte for byte. Exit codes: 0 = identical, 2 = it differs, 1 = it couldn't be read.

## 9. Troubleshooting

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
| | `Ctrl+Z` | Undo: review actions in Review, this conversation's edits in edit mode, bulk changes in Finder and Settings |
| | `Ctrl+1` / `Ctrl+2` / `Ctrl+3` | Review / Finder / Settings |
| | `Ctrl+,` | Settings |
| | `Ctrl+F` / `Ctrl+H` | Search / replace in Finder |
| | `Ctrl+B` | Toggle sidebar |
| | `Ctrl+Q` (Linux) | Quit; on Windows use *File → Quit* or close the window |
| Reviewing | `→` `K` / `←` `A` / `S` | Keep / Archive / Skip |
| | `↑` / `↓` | Previous / next conversation |
| | `N` | New conversation |
| | `E` or `Ctrl+E` | Start editing |
| | `T` | Tags of this conversation |
| Tag popup | `Enter` / `Tab` / `↑` `↓` | Add / complete / pick a suggestion |
| | `Backspace` (empty field), `Esc` | Remove last tag, close |
| | `Ctrl+F` | Search in Finder |
| Finder | `Enter` / `↓` in a field | Move into the results |
| | `↑` / `↓`, `Enter`, `Esc` | Pick a result (preview), open it in Review, back to the search field |
| | `Space` (replace open) | Check / uncheck the selected match |
| | `Esc` in the replacement field | Close replace |
| After archiving | `1`–`4`, `Esc` | Archive reason, or none |
| Editing | `Tab` / `Shift+Tab`, `↑` `↓` at the edges | Move between turns |
| | `Shift+Enter` (or `Ctrl+Enter`) | Add the next turn below |
| | `Ctrl+D` | Delete turn |
| | `Alt+↑` / `Alt+↓` | Move turn |
| | `Ctrl+Z` | Undo this conversation's last edit (whole turns, not single characters) |
| | `Ctrl+E` | Stop editing |
