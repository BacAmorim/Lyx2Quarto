"""Modular, brace-aware LaTeX cleaner for LyX-exported .tex files."""

from __future__ import annotations

from dataclasses import dataclass, field
import re


_LANG_MAP = {
    "portuges": "pt",
    "portuguese": "pt",
    "brazil": "pt",
    "brazilian": "pt",
    "english": "en",
    "american": "en",
    "british": "en",
    "ukenglish": "en",
    "usenglish": "en",
    "spanish": "es",
    "french": "fr",
    "francais": "fr",
    "german": "de",
    "ngerman": "de",
    "italian": "it",
}

_PROBLEMATIC_PACKAGES = {"bm", "dsfont", "stackengine", "tcolorbox"}


@dataclass
class TexMetadata:
    """Metadata extracted from a LyX-exported LaTeX document."""

    lang: str | None = None
    has_today: bool = False
    bibliographies: list[str] = field(default_factory=list)
    eqs_within_sections: bool = False
    image_paths: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)


@dataclass
class CleanResult:
    """Result of cleaning a LyX-exported LaTeX document."""

    tex: str
    callouts: dict[str, str]
    boxes: list[str]
    metadata: TexMetadata


def _is_escaped(text: str, idx: int) -> bool:
    """Return True if the character at idx is preceded by an odd number of backslashes."""
    backslashes = 0
    pos = idx - 1
    while pos >= 0 and text[pos] == "\\":
        backslashes += 1
        pos -= 1
    return (backslashes % 2) == 1


def find_matching_brace(text: str, open_idx: int) -> int:
    """Return index of the '}' matching the '{' at open_idx, or -1 if unbalanced."""
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != "{":
        raise ValueError(f"Expected '{{' at index {open_idx}")

    depth = 0
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "%" and not _is_escaped(text, i):
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "{" and not _is_escaped(text, i):
            depth += 1
        elif ch == "}" and not _is_escaped(text, i):
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def find_matching_bracket(text: str, open_idx: int) -> int:
    """Return index of the ']' matching '[' at open_idx, respecting braces."""
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != "[":
        raise ValueError(f"Expected '[' at index {open_idx}")

    brace_depth = 0
    i = open_idx + 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "%" and not _is_escaped(text, i):
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "{" and not _is_escaped(text, i):
            brace_depth += 1
        elif ch == "}" and not _is_escaped(text, i):
            if brace_depth > 0:
                brace_depth -= 1
        elif ch == "]" and brace_depth == 0 and not _is_escaped(text, i):
            return i
        i += 1
    return -1


def read_latex_arg(text: str, start_idx: int) -> tuple[str, int, int, bool] | None:
    """Read one LaTeX argument starting at or after start_idx.

    Returns (arg_content, arg_start, arg_end, was_braced), or None if EOF.
    """
    n = len(text)
    i = start_idx
    while i < n and text[i].isspace():
        i += 1
    if i >= n:
        return None

    if text[i] == "{":
        end_brace = find_matching_brace(text, i)
        if end_brace == -1:
            return None
        return (text[i + 1 : end_brace], i, end_brace + 1, True)

    if text[i] == "\\":
        j = i + 1
        if j < n and text[j].isalpha():
            while j < n and text[j].isalpha():
                j += 1
        elif j < n:
            j += 1
        return (text[i:j], i, j, False)

    return (text[i], i, i + 1, False)


def _is_control_seq_boundary(text: str, end_of_name: int) -> bool:
    """Return True if the character after a control sequence name is not an ASCII letter."""
    return end_of_name >= len(text) or not text[end_of_name].isalpha()


def extract_metadata(tex: str) -> TexMetadata:
    """Extract language, date, bibliography, equation numbering, and image paths."""
    meta = TexMetadata()

    doc_match = re.search(r"\\documentclass\s*(?:\[([^\]]*)\])?\s*\{", tex)
    if doc_match and doc_match.group(1):
        for opt in doc_match.group(1).split(","):
            key = opt.strip().lower()
            if key in _LANG_MAP:
                meta.lang = _LANG_MAP[key]
                break

    if meta.lang is None:
        babel_match = re.search(r"\\usepackage\s*\[([^\]]*)\]\s*\{babel\}", tex)
        if babel_match:
            for opt in babel_match.group(1).split(","):
                key = opt.strip().lower()
                if key in _LANG_MAP:
                    meta.lang = _LANG_MAP[key]
                    break

    if re.search(r"\\date\s*\{\s*\\today\s*\}", tex):
        meta.has_today = True

    if re.search(r"\\numberwithin\s*\{\s*equation\s*\}\s*\{\s*section\s*\}", tex):
        meta.eqs_within_sections = True

    for bib_match in re.finditer(r"\\bibliography\s*\{([^}]+)\}", tex):
        for item in bib_match.group(1).split(","):
            cleaned = item.strip()
            if cleaned:
                if not cleaned.endswith(".bib"):
                    cleaned += ".bib"
                if cleaned not in meta.bibliographies:
                    meta.bibliographies.append(cleaned)

    for bib_match in re.finditer(r"\\addbibresource\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", tex):
        cleaned = bib_match.group(1).strip()
        if cleaned and cleaned not in meta.bibliographies:
            meta.bibliographies.append(cleaned)

    for img_match in re.finditer(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", tex):
        path_str = img_match.group(1).strip()
        if path_str:
            meta.image_paths.append(path_str)

    return meta


def strip_problematic_preamble(tex: str) -> tuple[str, int]:
    """Remove preamble packages/macros that Pandoc cannot convert cleanly."""
    removed = 0

    def _pkg_repl(match: re.Match[str]) -> str:
        nonlocal removed
        pkgs = [p.strip() for p in match.group(2).split(",") if p.strip()]
        kept = [p for p in pkgs if p not in _PROBLEMATIC_PACKAGES]
        if len(kept) == len(pkgs):
            return match.group(0)
        removed += len(pkgs) - len(kept)
        if not kept:
            return ""
        opts = match.group(1) or ""
        trailing_nl = "\n" if match.group(0).endswith("\n") else ""
        return f"\\usepackage{opts}{{{','.join(kept)}}}{trailing_nl}"

    tex = re.sub(
        r"^[ \t]*\\usepackage(\s*\[[^\]]*\])?\s*\{([^}]+)\}[ \t]*\n?",
        _pkg_repl,
        tex,
        flags=re.MULTILINE,
    )

    tex, n_stack = re.subn(r"^[ \t]*\\stackMath[ \t]*\n?", "", tex, flags=re.MULTILINE)
    removed += n_stack

    tex, n_tab = re.subn(
        r"^[ \t]*\\providecommand\{\\tabularnewline\}\{\\\\\}[ \t]*\n?",
        "",
        tex,
        flags=re.MULTILINE,
    )
    removed += n_tab

    # Strip \NewDocumentCommand / \DeclareDocumentCommand / \RenewDocumentCommand blocks
    # whose body uses low-level TeX box/stack primitives (e.g. \strikematrix).
    cmd_pattern = re.compile(r"\\(?:New|Declare|Renew)DocumentCommand\s*")
    out: list[str] = []
    pos = 0
    while True:
        m = cmd_pattern.search(tex, pos)
        if not m:
            out.append(tex[pos:])
            break
        cur = m.end()
        arg1 = read_latex_arg(tex, cur)
        arg2 = read_latex_arg(tex, arg1[2]) if arg1 else None
        arg3 = read_latex_arg(tex, arg2[2]) if arg2 else None
        if not (arg1 and arg2 and arg3):
            out.append(tex[pos : m.end()])
            pos = m.end()
            continue

        body = arg3[0]
        if any(tok in body for tok in ("\\setbox", "\\stackengine", "\\usebox", "\\box")):
            out.append(tex[pos : m.start()])
            end_pos = arg3[2]
            if end_pos < len(tex) and tex[end_pos] == "\n":
                end_pos += 1
            pos = end_pos
            removed += 1
        else:
            out.append(tex[pos : m.end()])
            pos = m.end()

    return "".join(out), removed


def replace_bm_with_boldsymbol(tex: str) -> tuple[str, int]:
    """Replace \\bm{...}, \\bm\\cmd, and \\bm x with \\boldsymbol{...}."""
    out: list[str] = []
    count = 0
    pos = 0
    n = len(tex)

    while pos < n:
        idx = tex.find("\\bm", pos)
        if idx == -1:
            out.append(tex[pos:])
            break

        if not _is_control_seq_boundary(tex, idx + 3) or _is_escaped(tex, idx):
            out.append(tex[pos : idx + 3])
            pos = idx + 3
            continue

        arg = read_latex_arg(tex, idx + 3)
        if arg is None:
            out.append(tex[pos : idx + 3])
            pos = idx + 3
            continue

        content, _, arg_end, _ = arg
        out.append(tex[pos:idx])
        out.append(f"\\boldsymbol{{{content}}}")
        pos = arg_end
        count += 1

    return "".join(out), count


def replace_mathds(tex: str) -> tuple[str, int]:
    """Replace \\mathds{1} with \\unicode{x1D7D9} and other \\mathds{X} with \\mathbb{X}."""
    out: list[str] = []
    count = 0
    pos = 0
    n = len(tex)

    while pos < n:
        idx = tex.find("\\mathds", pos)
        if idx == -1:
            out.append(tex[pos:])
            break

        if not _is_control_seq_boundary(tex, idx + 7) or _is_escaped(tex, idx):
            out.append(tex[pos : idx + 7])
            pos = idx + 7
            continue

        arg = read_latex_arg(tex, idx + 7)
        if arg is None:
            out.append(tex[pos : idx + 7])
            pos = idx + 7
            continue

        content, _, arg_end, _ = arg
        out.append(tex[pos:idx])
        if content.strip() == "1":
            out.append("\\unicode{x1D7D9}")
        else:
            out.append(f"\\mathbb{{{content}}}")
        pos = arg_end
        count += 1

    return "".join(out), count


def convert_lyx_macros(tex: str) -> tuple[str, int]:
    """Convert LyX \\global\\long\\def\\cmd#1#2{body} to \\newcommand{\\cmd}[n]{body}."""
    pattern = re.compile(
        r"\\global\s*\\long\s*\\def\s*(\\[A-Za-z@]+)((?:#[1-9])*)%?\s*\{"
    )
    out: list[str] = []
    pos = 0
    count = 0

    while True:
        m = pattern.search(tex, pos)
        if not m:
            out.append(tex[pos:])
            break

        open_brace = m.end() - 1
        close_brace = find_matching_brace(tex, open_brace)
        if close_brace == -1:
            out.append(tex[pos : m.end()])
            pos = m.end()
            continue

        cmd = m.group(1)
        params = m.group(2)
        n_args = len(re.findall(r"#([1-9])", params))
        body = tex[open_brace + 1 : close_brace]

        out.append(tex[pos : m.start()])
        if n_args > 0:
            out.append(f"\\newcommand{{{cmd}}}[{n_args}]{{{body}}}")
        else:
            out.append(f"\\newcommand{{{cmd}}}{{{body}}}")
        pos = close_brace + 1
        count += 1

    return "".join(out), count


def _extract_tcolorbox_title(opts: str) -> str:
    """Extract the value of title=... from a tcolorbox option string."""
    m = re.search(r"(?:^|,)\s*title\s*=", opts)
    if not m:
        return ""
    idx = m.end()
    while idx < len(opts) and opts[idx].isspace():
        idx += 1
    if idx >= len(opts):
        return ""

    if opts[idx] == "{":
        end = find_matching_brace(opts, idx)
        raw = opts[idx + 1 : end] if end != -1 else opts[idx + 1 :]
    else:
        brace_depth = 0
        end = idx
        while end < len(opts):
            ch = opts[end]
            if ch == "{" and not _is_escaped(opts, end):
                brace_depth += 1
            elif ch == "}" and brace_depth > 0 and not _is_escaped(opts, end):
                brace_depth -= 1
            elif ch == "," and brace_depth == 0:
                break
            end += 1
        raw = opts[idx:end]

    return re.sub(r"\s+", " ", raw).strip()


def convert_tcolorboxes(tex: str) -> tuple[str, dict[str, str]]:
    """Replace \\begin{tcolorbox}...\\end{tcolorbox} with paragraph sentinels."""
    begin_re = re.compile(r"\\begin\{tcolorbox\}")
    end_re = re.compile(r"\\end\{tcolorbox\}")
    callouts: dict[str, str] = {}
    out: list[str] = []
    pos = 0
    counter = 0

    while True:
        m = begin_re.search(tex, pos)
        if not m:
            out.append(tex[pos:])
            break

        cur = m.end()
        while cur < len(tex) and tex[cur].isspace():
            cur += 1

        title = ""
        body_start = m.end()
        if cur < len(tex) and tex[cur] == "[":
            end_bracket = find_matching_bracket(tex, cur)
            if end_bracket != -1:
                title = _extract_tcolorbox_title(tex[cur + 1 : end_bracket])
                body_start = end_bracket + 1

        # Find matching \end{tcolorbox}
        depth = 1
        scan = body_start
        end_match: re.Match[str] | None = None
        while depth > 0:
            next_b = begin_re.search(tex, scan)
            next_e = end_re.search(tex, scan)
            if next_e is None:
                break
            if next_b is not None and next_b.start() < next_e.start():
                depth += 1
                scan = next_b.end()
            else:
                depth -= 1
                if depth == 0:
                    end_match = next_e
                    break
                scan = next_e.end()

        if end_match is None:
            out.append(tex[pos : m.end()])
            pos = m.end()
            continue

        counter += 1
        cid = f"{counter:04d}"
        callouts[cid] = title
        inner_body = tex[body_start : end_match.start()].strip()

        out.append(tex[pos : m.start()])
        out.append(
            f"\n\n\\par\nLYXTOQUARTOCALLOUTSTART{cid}\n\\par\n"
            f"{inner_body}\n"
            f"\\par\nLYXTOQUARTOCALLOUTEND{cid}\n\\par\n\n"
        )
        pos = end_match.end()

    return "".join(out), callouts


def _unwrap_minipage_center(content: str) -> str | None:
    """If content wraps a minipage environment, strip minipage (and outer center)."""
    s = content.strip()
    if s.startswith("%"):
        nl = s.find("\n")
        s = s[nl + 1 :].lstrip() if nl != -1 else ""

    if not s.startswith("\\begin{minipage}"):
        return None

    idx = len("\\begin{minipage}")
    # Optional [pos]
    while idx < len(s) and s[idx].isspace():
        idx += 1
    if idx < len(s) and s[idx] == "[":
        end_b = find_matching_bracket(s, idx)
        if end_b == -1:
            return None
        idx = end_b + 1
    # Required {width}
    width_arg = read_latex_arg(s, idx)
    if width_arg is None:
        return None
    idx = width_arg[2]
    if idx < len(s) and s[idx] == "%":
        idx += 1

    end_mp = s.rfind("\\end{minipage}")
    if end_mp == -1:
        return None

    inner = s[idx:end_mp].strip()
    center_m = re.match(
        r"^\\begin\{center\}\s*(.*?)\s*(?:\\par\s*)?\\end\{center\}\s*%?$",
        inner,
        flags=re.DOTALL,
    )
    if center_m:
        inner = center_m.group(1).strip()
    return inner


def convert_boxed_minipages(tex: str) -> tuple[str, list[str]]:
    """Convert \\noindent\\fbox{\\begin{minipage}...} dividers into sentinels."""
    fbox_re = re.compile(r"(?:\\noindent\s*)?\\fbox\s*\{")
    out: list[str] = []
    boxes: list[str] = []
    pos = 0

    while True:
        m = fbox_re.search(tex, pos)
        if not m:
            out.append(tex[pos:])
            break

        open_brace = m.end() - 1
        close_brace = find_matching_brace(tex, open_brace)
        if close_brace == -1:
            out.append(tex[pos : m.end()])
            pos = m.end()
            continue

        inner = tex[open_brace + 1 : close_brace]
        unwrapped = _unwrap_minipage_center(inner)
        if unwrapped is None:
            out.append(tex[pos : m.end()])
            pos = m.end()
            continue

        bid = f"{len(boxes) + 1:04d}"
        boxes.append(unwrapped)
        out.append(tex[pos : m.start()])
        out.append(
            f"\n\n\\par\nLYXTOQUARTOBOXSTART{bid}\n\\par\n"
            f"{unwrapped}\n"
            f"\\par\nLYXTOQUARTOBOXEND{bid}\n\\par\n\n"
        )
        pos = close_brace + 1

    return "".join(out), boxes


def cleanup_lyx_boilerplate(tex: str, *, strip_today: bool = True) -> tuple[str, dict[str, int]]:
    """Clean \\tabularnewline, lyxcode, \\tableofcontents, and \\date{\\today}."""
    counts = {"tabularnewline": 0, "lyxcode": 0, "toc_stripped": 0, "today_stripped": 0}

    tex, n_tab = re.subn(r"\\tabularnewline\b", r"\\\\", tex)
    counts["tabularnewline"] = n_tab

    tex, n_lb = re.subn(r"\\begin\{lyxcode\}", r"\\begin{verbatim}", tex)
    tex, _ = re.subn(r"\\end\{lyxcode\}", r"\\end{verbatim}", tex)
    counts["lyxcode"] = n_lb

    tex, n_toc = re.subn(
        r"\\tableofcontents(?:\{\})?\s*(?:\\(?:pagebreak|newpage)(?:\{\})?\s*)?",
        "\n",
        tex,
    )
    counts["toc_stripped"] = n_toc

    if strip_today:
        tex, n_today = re.subn(r"^[ \t]*\\date\s*\{\s*\\today\s*\}[ \t]*\n?", "", tex, flags=re.MULTILINE)
        counts["today_stripped"] = n_today

    return tex, counts


def _unwrap_command_braced(text: str, cmd: str, wrap_left: str, wrap_right: str) -> tuple[str, int]:
    """Replace \\cmd{body} (brace-aware) with wrap_left + body + wrap_right."""
    out: list[str] = []
    pos = 0
    count = 0
    needle = f"\\{cmd}"
    n_len = len(needle)

    while pos < len(text):
        idx = text.find(needle, pos)
        if idx == -1:
            out.append(text[pos:])
            break
        if not _is_control_seq_boundary(text, idx + n_len) or _is_escaped(text, idx):
            out.append(text[pos : idx + n_len])
            pos = idx + n_len
            continue

        arg = read_latex_arg(text, idx + n_len)
        if arg is None or not arg[3]:
            out.append(text[pos : idx + n_len])
            pos = idx + n_len
            continue

        content, _, arg_end, _ = arg
        out.append(text[pos:idx])
        out.append(f"{wrap_left}{content}{wrap_right}")
        pos = arg_end
        count += 1

    return "".join(out), count


def clean_mathjax_compat(tex: str) -> tuple[str, dict[str, int]]:
    """Replace MathJax-unsupported LaTeX commands (\\hfill, \\protect, \\ensuremath)."""
    counts = {"hfill_replaced": 0, "protect_stripped": 0, "ensuremath_unwrapped": 0}

    tex, n_hfill = re.subn(r"\\hfill(?![A-Za-z])[ \t]?", r"\\qquad ", tex)
    counts["hfill_replaced"] = n_hfill

    tex, n_protect = re.subn(r"\\protect(?![A-Za-z])[ \t]*", "", tex)
    counts["protect_stripped"] = n_protect

    # Inside \text{...}, unwrap \ensuremath{X} -> $X$ so MathJax renders math cleanly.
    out: list[str] = []
    pos = 0
    n_ensure = 0
    while pos < len(tex):
        idx = tex.find("\\text", pos)
        if idx == -1:
            out.append(tex[pos:])
            break
        if not _is_control_seq_boundary(tex, idx + 5) or _is_escaped(tex, idx):
            out.append(tex[pos : idx + 5])
            pos = idx + 5
            continue
        arg = read_latex_arg(tex, idx + 5)
        if arg is None or not arg[3]:
            out.append(tex[pos : idx + 5])
            pos = idx + 5
            continue
        inner, _, arg_end, _ = arg
        if "\\ensuremath" in inner:
            inner, k = _unwrap_command_braced(inner, "ensuremath", "$", "$")
            n_ensure += k
        out.append(tex[pos:idx])
        out.append(f"\\text{{{inner}}}")
        pos = arg_end
    tex = "".join(out)

    # Unwrap any remaining \ensuremath{X} (already in math mode) -> {X}.
    tex, n_rest = _unwrap_command_braced(tex, "ensuremath", "{", "}")
    counts["ensuremath_unwrapped"] = n_ensure + n_rest

    return tex, counts


def rewrite_image_paths(tex: str, image_map: dict[str, str]) -> str:
    """Rewrite \\includegraphics{old} targets using image_map."""
    if not image_map:
        return tex

    def _repl(match: re.Match[str]) -> str:
        prefix, path_str, suffix = match.group(1), match.group(2).strip(), match.group(3)
        new_path = image_map.get(path_str, path_str)
        return f"{prefix}{new_path}{suffix}"

    return re.sub(
        r"(\\includegraphics\s*(?:\[[^\]]*\])?\s*\{)([^}]+)(\})",
        _repl,
        tex,
    )


def clean_tex(tex: str, image_map: dict[str, str] | None = None) -> CleanResult:
    """Run all LaTeX cleaning steps on a LyX-exported .tex string."""
    meta = extract_metadata(tex)

    tex, preamble_removed = strip_problematic_preamble(tex)
    tex, bm_count = replace_bm_with_boldsymbol(tex)
    tex, mathds_count = replace_mathds(tex)
    tex, macro_count = convert_lyx_macros(tex)
    tex, callouts = convert_tcolorboxes(tex)
    tex, boxes = convert_boxed_minipages(tex)
    tex, bp_counts = cleanup_lyx_boilerplate(tex, strip_today=meta.has_today)
    tex, mj_counts = clean_mathjax_compat(tex)

    if image_map:
        tex = rewrite_image_paths(tex, image_map)

    meta.stats = {
        "preamble_removed": preamble_removed,
        "bm_replaced": bm_count,
        "mathds_replaced": mathds_count,
        "macros_converted": macro_count,
        "tcolorbox_converted": len(callouts),
        "fbox_converted": len(boxes),
        **bp_counts,
        **mj_counts,
    }

    return CleanResult(tex=tex, callouts=callouts, boxes=boxes, metadata=meta)
