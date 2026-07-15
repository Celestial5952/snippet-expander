# Installing Snippet Expander

Snippet Expander works on both **X11** and **Wayland**, but the two use different
input mechanisms:

| Session | Capture / inject | Extra setup |
|---------|------------------|-------------|
| **X11** | XRecord + XTEST (`libX11`/`libXtst`) | **None** — works immediately |
| **Wayland** | evdev + uinput (`/dev/input`, `/dev/uinput`) | Join the `input` group, then log out/in |

First, check which session you're in:

```bash
echo "$XDG_SESSION_TYPE"      # -> x11  or  wayland
```

The app auto-detects this at launch; you can override it in **Preferences → Input
backend**.

---

## 1. Install the package

### Option A — install the .deb (recommended)

```bash
# Build it (from the source checkout)
./scripts/build-deb.sh
# Install
sudo apt install ./dist/snippet-expander_0.1.0_all.deb
```

Using `apt install ./file.deb` (rather than `dpkg -i`) pulls in dependencies
automatically. The package installs:

- the app to `/usr/lib/python3/dist-packages/snippet_expander`
- a `snippet-expander` launcher in `/usr/bin`
- a desktop entry + icon (appears in your app grid)
- a `/dev/uinput` udev rule (for the Wayland backend)

### Option B — run from source (no install)

Install the runtime dependencies, then run the launcher script:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 \
                 libx11-6 libxtst6 libxkbcommon0 \
                 python3-evdev gir1.2-ayatanaappindicator3-0.1
./run.sh
```

**Dependencies at a glance**

| Purpose | Packages |
|---------|----------|
| Required (both sessions) | `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1` |
| X11 backend | `libx11-6`, `libxtst6` |
| Wayland backend | `libxkbcommon0`, `python3-evdev` |
| Tray icon | `gir1.2-ayatanaappindicator3-0.1` |

There are **no `pip` dependencies** — everything comes from `apt`.

---

## 2a. Finish setup on X11

Nothing to do. Launch it:

```bash
snippet-expander     # or find "Snippet Expander" in your app menu
```

Type one of the sample triggers (`;sig`, `;date`, `;addr`) in any text field and it
will expand. Manage your own combos in the window.

---

## 2b. Finish setup on Wayland

Wayland blocks global keyboard access for security, so the app reads keyboards
directly via evdev and injects through a virtual `uinput` keyboard. That needs two
permissions:

1. **Read `/dev/input/event*`** — join the `input` group.
2. **Write `/dev/uinput`** — provided by the udev rule (shipped with the `.deb`; run
   the script below if you installed from source).

### One-time setup

```bash
# From the source checkout — installs the udev rule AND adds you to 'input':
sudo ./scripts/setup-permissions.sh
```

or do it manually:

```bash
sudo usermod -aG input "$USER"
# (the .deb already installed the /dev/uinput udev rule; from source, add it:)
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' \
  | sudo tee /etc/udev/rules.d/99-snippet-expander-uinput.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```

### Then LOG OUT and log back in

Group membership only takes effect in a new login session. After logging back in,
verify:

```bash
id -nG | tr ' ' '\n' | grep -x input      # should print: input
test -w /dev/uinput && echo "uinput OK"    # should print: uinput OK
```

Now launch `snippet-expander` and test a trigger.

---

## 3. Recommended options

Open **Preferences** (Ctrl+,) and set:

- **Keep running in the background** — so expansion keeps working after you close the
  window. Re-open it any time from the app menu or the tray icon.
- **Show tray icon** — quick pause/resume and quit.
- **Launch at login** — start automatically. (Autostart entry:
  `~/.config/autostart/com.snchomelab.SnippetExpander.desktop`.)
- **Injection method**:
  - *Type* (default) — synthesises keystrokes.
  - *Paste* — copies to clipboard and sends **Ctrl+V**. Best for multi-line snippets
    and emoji. Note: terminals use **Ctrl+Shift+V**, so paste mode may not work there.

Your data lives in:

- Combos: `~/.local/share/com.snchomelab.SnippetExpander/combos.json`
- Settings: `~/.config/com.snchomelab.SnippetExpander/settings.json`

---

## 4. Troubleshooting

| Symptom | Fix |
|---------|-----|
| Toast: "Expansion inactive…" on Wayland | You haven't joined `input` or haven't logged out/in yet. See §2b. |
| Nothing expands on Wayland after re-login | Confirm `id -nG` shows `input` and `test -w /dev/uinput` passes. |
| Paste mode does nothing in a terminal | Terminals need Ctrl+Shift+V; use *Type* mode there. |
| Accented/emoji chars missing (evdev, *Type* mode) | They auto-fall-back to paste; ensure a clipboard is available, or switch to *Paste* mode. |
| No tray icon | Install `gir1.2-ayatanaappindicator3-0.1`; on GNOME ensure the AppIndicator extension is enabled. |
| Wrong backend chosen | Override it in Preferences → Input backend, then relaunch. |

---

## 5. Uninstall

```bash
sudo apt remove snippet-expander
# optional: remove your data and the group membership
rm -rf ~/.local/share/com.snchomelab.SnippetExpander \
       ~/.config/com.snchomelab.SnippetExpander \
       ~/.config/autostart/com.snchomelab.SnippetExpander.desktop
sudo gpasswd -d "$USER" input          # if you no longer want evdev access
```
