# Lyx2Quarto

Convert `.lyx` documents into clean, interactive **Quarto HTML** (with optional one-click **Quarto Pub** publishing) using the pipeline:

```text
.lyx ─(lyx)─▶ .tex ─(cleaner)─▶ cleaned .tex ─(pandoc)─▶ .qmd ─(quarto)─▶ .html
```

Zero third-party Python dependencies (standard library only).

## Features

- **Brace-aware LaTeX cleanup for Pandoc/MathJax:**
  - `\bm{...}` / `\bm\alpha` / `\bm x` → `\boldsymbol{...}`
  - `\mathds{1}` → `\unicode{x1D7D9}` (double-struck `𝟙`), other `\mathds{X}` → `\mathbb{X}`
  - `\global\long\def` LyX math macros → `\newcommand`
  - `tcolorbox` environments → native Quarto callout blocks (`::: {.callout-note}`)
  - Boxed `minipage` lecture dividers (`\noindent\fbox{\begin{minipage}...}`) → centered `.lyx-boxed` blocks
  - `\tabularnewline` → `\\`, `lyxcode` → `verbatim`, strips `\tableofcontents{}` / `\date{\today}` and low-level box macros (like `\setbox`/`\stackengine`)
- **MathJax AMS equation numbering & `\eqref` support:**
  - Restores Pandoc equation reference links back to `$\eqref{...}$` and `$\ref{...}$`
  - Configures `window.MathJax = { tex: { tags: 'ams', useLabelIds: true } }` before the MathJax loader
- **PDF figures → SVG:** Automatically converts referenced `.pdf` figures to `.svg` via `pdftocairo`.
- **Quarto Pub publishing (`--publish`):**
  - Keeps persistent build state + `_publish.yml` in a hidden `.lyx2quarto/<stem>/` folder so updates overwrite the same URL
  - Automatically suggests an **ASCII-only URL slug** (stripping accents/diacritics) while preserving your accented document title inside the rendered HTML
- **Right-click file-manager menus:** Built-in installers for **KDE Dolphin**, **GNOME Nautilus**, and **macOS Finder Quick Actions**.

## Prerequisites

Install these external tools on your system:

- **Python** 3.10+
- **LyX** (`lyx`, or `/Applications/LyX.app` on macOS)
- **Pandoc** (`pandoc`)
- **Quarto** (`quarto`)
- **Poppler** (`pdftocairo`, optional — converts `.pdf` figures to `.svg` for HTML)

Verify your setup anytime with:

```bash
lyx2quarto --check
```

## Installation

### Option 1: Install globally with `pipx` or `pip`

```bash
pipx install git+https://github.com/BacAmorim/Lyx2Quarto.git
# or:
pip install --user git+https://github.com/BacAmorim/Lyx2Quarto.git
```

### Option 2: Run from a cloned repository

```bash
git clone https://github.com/BacAmorim/Lyx2Quarto.git
cd Lyx2Quarto
./lyx2quarto.py --check
```

## CLI Usage

```bash
# Convert to a self-contained HTML file next to the .lyx file
lyx2quarto notes.lyx

# Custom output path or persistent build directory
lyx2quarto notes.lyx -o out/notes.html
lyx2quarto notes.lyx --work-dir ./build --keep-temp

# Convert & publish interactively to Quarto Pub
lyx2quarto notes.lyx --publish

# Switch math engine or disable embedded resources / TOC
lyx2quarto notes.lyx --math-method katex
lyx2quarto notes.lyx --no-embed --no-toc
```

## Right-Click File Manager Integration

Install the right-click **Convert to HTML** and **Convert & Publish to Quarto Pub** actions for your desktop environment:

```bash
# Auto-detect (KDE, GNOME, or macOS)
lyx2quarto --install-menu

# Or pick explicitly:
lyx2quarto --install-menu kde     # KDE Dolphin (~/.local/share/kio/servicemenus/)
lyx2quarto --install-menu gnome   # GNOME Nautilus (~/.local/share/nautilus/scripts/)
lyx2quarto --install-menu macos   # macOS Finder Quick Actions (~/Library/Services/)

# Uninstall anytime:
lyx2quarto --uninstall-menu
```

### Notes per Desktop

- **KDE Dolphin:** Actions appear directly in the right-click menu on `.lyx` files as **LyX to Quarto: Convert to HTML** and **LyX to Quarto: Convert & Publish to Quarto Pub**. *(On Plasma 6 / KIO 6.29, `X-KDE-Submenu` is omitted intentionally to avoid a KIO submenu visibility regression.)*
- **GNOME (Ubuntu / Fedora):** Right-click a `.lyx` file → **Scripts → LyX to Quarto** → **Convert to HTML** or **Convert & Publish to Quarto Pub**.
- **macOS Finder:** Right-click a `.lyx` file → **Quick Actions** (or **Services**) → **LyX to Quarto: Convert to HTML** or **LyX to Quarto: Convert & Publish to Quarto Pub**. If macOS asks for Finder/Terminal automation permission on first run, allow it in **System Settings → Privacy & Security → Automation**.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
