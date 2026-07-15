# Snippet Expander

A system-wide **text expander** for Ubuntu / GNOME, built with GTK 4 and
libadwaita — inspired by [Beeftext](https://github.com/xmichelo/Beeftext).

Type a short **trigger** like `;sig` and it's instantly replaced with a longer
**snippet** — your signature, an address, a canned reply — in *any* application.

![Snippet Expander](data/icons/com.snchomelab.SnippetExpander.svg)

- ⚡ Works everywhere — email, chat, editors, terminals
- 🧩 Organise snippets into groups, search, enable/disable
- 🧮 Dynamic variables: date, time, clipboard, cursor position, **interactive prompts**
- 📥 Import your existing **Beeftext** combos (syntax is translated automatically)
- 🖥️ Runs on both **X11** and **Wayland**
- 🪶 Zero Python dependencies beyond PyGObject — no `pip` needed

---

## Install

```bash
# Build the .deb from source, then install (pulls in dependencies)
./scripts/build-deb.sh
sudo apt install ./dist/snippet-expander_0.1.0_all.deb
```

Or just run it without installing:

```bash
./run.sh
```

**Wayland users:** do this once, then log out and back in:

```bash
sudo usermod -aG input "$USER"
```

Full details (X11 vs. Wayland, dependencies, troubleshooting) are in
**[INSTALL.md](INSTALL.md)**.

---

## Using it

### 1. Launch

Open **Snippet Expander** from your app grid, or run `snippet-expander`.
It opens a window and also runs in the background so expansion keeps working
after you close the window. A tray icon lets you pause or quit.

### 2. Create a combo

Click **➕ New combo** and fill in:

| Field | Meaning |
|-------|---------|
| **Trigger** | The text you type, e.g. `;sig` or `/addr` |
| **Replacement** | What it expands to (can be multiple lines) |
| **Group** | Optional folder to organise combos |
| **Case sensitive** | Require the trigger's exact capitalisation |
| **Word boundary** | Only fire after a space or punctuation |

Save it, then type the trigger anywhere — it expands as you finish typing it.

### 3. Use variables

Put any of these inside a replacement (click the **➕** in the editor to insert):

| Variable | Expands to |
|----------|-----------|
| `{date}` | Today's date (or `{date:%Y-%m-%d}` for a custom format) |
| `{time}` | Current time (or `{time:%H:%M}`) |
| `{clipboard}` | Whatever is on your clipboard |
| `{cursor}` | Where the cursor ends up after expanding |
| `{input:Label}` | **Pops up a box asking you for a value** when the combo fires |
| `{{` / `}}` | A literal `{` or `}` |

**Example** — a follow-up email with prompts:

```
Hi {input:First name},

Thanks for your time today. I'll follow up on {input:Date}.

Best,
Stephen
```

Typing its trigger opens a small dialog for *First name* and *Date*, then
inserts the finished text.

### 4. Import from Beeftext

**Menu (☰) → Import Beeftext…** and pick your Beeftext `.json` export.
Beeftext's `#{...}` syntax (including `#{input:…}` and Qt date formats like
`#{dateTime:MM-dd-yyyy}`) is translated to the equivalent Snippet Expander
variables automatically.

### 5. Pause / preferences

- The **tray icon** or the header **⏸ button** pause/resume expansion instantly.
- **Preferences** (Ctrl+,) — enable/disable globally, choose the input backend,
  pick the injection method (type vs. paste), and toggle **Launch at login**.

### Keyboard shortcuts

| Shortcut | Action |
|----------|--------|
| Ctrl+N | New combo |
| Ctrl+F | Search |
| Ctrl+, | Preferences |
| Ctrl+Q | Quit |

---

## How it works

Snippet Expander watches your keystrokes globally, matches them against your
triggers, then deletes the trigger and injects the replacement:

```
keystrokes ─► capture (X11 XRecord / Wayland evdev)
                 │  decoded text
                 ▼
           matching engine  (buffer · triggers · variables)
                 │  replace(trigger, snippet)
                 ▼
           injection (type real keys, or paste for emoji/Unicode)
```

Your data lives in:

- Combos: `~/.local/share/com.snchomelab.SnippetExpander/combos.json`
- Settings: `~/.config/com.snchomelab.SnippetExpander/settings.json`

## Development / tests

```bash
python3 -m unittest discover -s tests -p 'test_*.py'   # headless unit tests
./tests/run_live.sh                                    # live tests (isolated Xvfb)
```

> Live injection tests refuse to run on a real desktop session (`:0`/`:1`) to
> avoid typing into your windows — they use a throwaway Xvfb display instead.

## License

MIT — see [LICENSE](LICENSE).
