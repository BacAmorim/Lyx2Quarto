"""Post-process Pandoc Markdown into a Quarto .qmd file and HTML header."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from .tex_cleaner import TexMetadata


HEADER_FILENAME = "lyx2quarto-header.html"


@dataclass
class QmdConfig:
    """Configuration for generating Quarto YAML front matter and header includes."""

    math_method: str = "mathjax"
    embed_resources: bool = True
    toc: bool = True
    toc_depth: int = 3
    number_sections: bool = True
    header_filename: str = HEADER_FILENAME


def build_header_html(math_method: str) -> str:
    """Build the HTML header snippet for MathJax AMS numbering and boxed dividers."""
    parts: list[str] = []
    if math_method == "mathjax":
        parts.append(
            "<script>\n"
            "window.MathJax = {\n"
            "  tex: {\n"
            "    tags: 'ams',\n"
            "    useLabelIds: true\n"
            "  }\n"
            "};\n"
            "</script>"
        )

    parts.append(
        "<style>\n"
        ".lyx-boxed {\n"
        "  border: 1px solid #6c757d;\n"
        "  border-radius: 4px;\n"
        "  padding: 0.65rem 1rem;\n"
        "  margin: 1.25rem 0;\n"
        "  text-align: center;\n"
        "  font-weight: 500;\n"
        "}\n"
        ".lyx-boxed > p:last-child {\n"
        "  margin-bottom: 0;\n"
        "}\n"
        "</style>"
    )
    return "\n".join(parts) + "\n"


def restore_eqrefs(md: str) -> str:
    """Restore Pandoc reference links for equations into MathJax $\\eqref{...}$."""
    link_inner = r"(?:\\.|[^\\\]\n])+"
    # Pattern 1: explicit \eqref{...} turned into [\[label\]](#label){reference-type="eqref" reference="label"}
    eqref_pat = re.compile(
        rf"\[{link_inner}\]\(#[^)\n]+\)\{{[^}}\n]*reference-type=\"eqref\"[^}}\n]*\}}"
    )

    def _extract_ref(attr_text: str) -> str | None:
        m = re.search(r'reference="([^"]+)"', attr_text)
        return m.group(1) if m else None

    def _repl_eqref(m: re.Match[str]) -> str:
        ref = _extract_ref(m.group(0))
        return f"$\\eqref{{{ref}}}$" if ref else m.group(0)

    md = eqref_pat.sub(_repl_eqref, md)

    # Pattern 2: LyX exports Eq.~(\ref{...}) which Pandoc turns into ([\[label\]](#label){reference-type="ref" reference="label"})
    paren_ref_pat = re.compile(
        rf"\(\[{link_inner}\]\(#[^)\n]+\)\{{[^}}\n]*reference-type=\"ref\"[^}}\n]*\}}\)"
    )

    def _repl_paren_ref(m: re.Match[str]) -> str:
        ref = _extract_ref(m.group(0))
        return f"$\\eqref{{{ref}}}$" if ref else m.group(0)

    md = paren_ref_pat.sub(_repl_paren_ref, md)

    # Pattern 3: bare \ref{eq:...} (without parens) -> $\ref{eq:...}$ for MathJax
    bare_eq_ref_pat = re.compile(
        rf"\[{link_inner}\]\(#[^)\n]+\)\{{[^}}\n]*reference-type=\"ref\"[^}}\n]*\}}"
    )

    def _repl_bare_eq_ref(m: re.Match[str]) -> str:
        ref = _extract_ref(m.group(0))
        if ref and ref.startswith(("eq:", "eq-")):
            return f"$\\ref{{{ref}}}$"
        return m.group(0)

    md = bare_eq_ref_pat.sub(_repl_bare_eq_ref, md)
    return md


def restore_sentinels(md: str, callouts: dict[str, str], boxes: list[str]) -> str:
    """Replace alphanumeric callout and box sentinels with Quarto fenced divs."""
    for cid, title in callouts.items():
        if title:
            escaped_title = title.replace('"', '\\"')
            opener = f'\n::: {{.callout-note title="{escaped_title}"}}\n'
        else:
            opener = "\n::: {.callout-note}\n"

        md = re.sub(
            rf"(?:^|\n)[ \t]*LYXTOQUARTOCALLOUTSTART{cid}[ \t]*(?:\n|$)",
            lambda _m, op=opener: f"\n{op}",
            md,
        )
        md = re.sub(
            rf"(?:^|\n)[ \t]*LYXTOQUARTOCALLOUTEND{cid}[ \t]*(?:\n|$)",
            "\n:::\n\n",
            md,
        )

    for idx in range(1, len(boxes) + 1):
        bid = f"{idx:04d}"
        md = re.sub(
            rf"(?:^|\n)[ \t]*LYXTOQUARTOBOXSTART{bid}[ \t]*(?:\n|$)",
            "\n::: {.lyx-boxed}\n",
            md,
        )
        md = re.sub(
            rf"(?:^|\n)[ \t]*LYXTOQUARTOBOXEND{bid}[ \t]*(?:\n|$)",
            "\n:::\n\n",
            md,
        )

    return md


def normalize_display_math(md: str) -> str:
    """Separate adjacent $$...$$ blocks and ensure blank lines around display math."""
    # Pandoc with --wrap=none can place `$$ $$\begin{...}` on one line between consecutive equations.
    md = re.sub(r"\$\$\s+\$\$", "$$\n\n$$", md)
    # Also ensure inline-trailing `text. $$\begin{...}` puts display math on its own paragraph.
    md = re.sub(r"([^\n])\s+(\$\$\\begin\{)", r"\1\n\n\2", md)
    md = re.sub(r"(\\end\{[^}]+\}\$\$)\s+([^\n])", r"\1\n\n\2", md)
    return md


def normalize_part_headings(md: str) -> str:
    """If Pandoc emitted H1 (# Part) and H3 (### Section) with no H2, shift H3..H6 up by 1."""
    lines = md.splitlines()
    has_h1 = any(re.match(r"^# [^#]", line) for line in lines)
    has_h2 = any(re.match(r"^## [^#]", line) for line in lines)
    has_h3 = any(re.match(r"^### [^#]", line) for line in lines)

    if not (has_h1 and not has_h2 and has_h3):
        return md

    shifted: list[str] = []
    in_fence = False
    for line in lines:
        if line.startswith("```"):
            in_fence = not in_fence
        if not in_fence:
            m = re.match(r"^(#{3,6})(\s+.*)$", line)
            if m:
                line = "#" * (len(m.group(1)) - 1) + m.group(2)
        shifted.append(line)
    return "\n".join(shifted) + ("\n" if md.endswith("\n") else "")


def _split_front_matter(md: str) -> tuple[str, str]:
    """Split optional leading YAML front matter (--- ... ---) from body."""
    m = re.match(r"^---\n(.*?)\n---\n?", md, flags=re.DOTALL)
    if not m:
        return "", md
    return m.group(1), md[m.end() :]


def _yaml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def to_ascii_title(text: str) -> str:
    """Strip accents/diacritics and collapse whitespace to produce an ASCII title."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_only).strip()


def _unquote_yaml_scalar(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        inner = s[1:-1]
        if s[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        else:
            inner = inner.replace("''", "'")
        return inner
    return s


def with_ascii_yaml_title(qmd_text: str, fallback_stem: str = "document") -> str:
    """Return qmd_text with its YAML front matter title transliterated to ASCII."""
    existing_yaml, body = _split_front_matter(qmd_text)
    fallback = to_ascii_title(fallback_stem) or "document"
    if not existing_yaml:
        return f"---\ntitle: {_yaml_quote(fallback)}\n---\n\n{qmd_text.lstrip()}"

    lines = existing_yaml.splitlines()
    new_lines: list[str] = []
    i = 0
    replaced = False
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^title\s*:(.*)$", ln)
        if m and not replaced:
            parts = [m.group(1).strip()]
            i += 1
            while i < len(lines) and lines[i].startswith((" ", "\t")):
                parts.append(lines[i].strip())
                i += 1
            raw_val = " ".join(p for p in parts if p and p not in ("|", ">", "|-", ">-"))
            ascii_val = to_ascii_title(_unquote_yaml_scalar(raw_val)) or fallback
            new_lines.append(f"title: {_yaml_quote(ascii_val)}")
            replaced = True
            continue
        new_lines.append(ln)
        i += 1

    if not replaced:
        new_lines.insert(0, f"title: {_yaml_quote(fallback)}")

    return "---\n" + "\n".join(new_lines) + "\n---\n" + body


def build_front_matter(
    existing_yaml: str,
    metadata: TexMetadata,
    config: QmdConfig,
    *,
    bib_paths: list[str] | None = None,
    resource_paths: list[str] | None = None,
) -> str:
    """Merge Pandoc's front matter with Quarto HTML rendering options."""
    lines = [ln for ln in existing_yaml.splitlines() if ln.strip()] if existing_yaml else []

    def _has_key(key: str) -> bool:
        return any(re.match(rf"^{re.escape(key)}\s*:", ln) for ln in lines)

    if metadata.lang and not _has_key("lang"):
        lines.append(f"lang: {metadata.lang}")

    if metadata.has_today and not _has_key("date"):
        lines.append("date: today")

    bibs = bib_paths if bib_paths is not None else metadata.bibliographies
    if bibs and not _has_key("bibliography"):
        if len(bibs) == 1:
            lines.append(f"bibliography: {_yaml_quote(bibs[0])}")
        else:
            lines.append("bibliography:")
            for b in bibs:
                lines.append(f"  - {_yaml_quote(b)}")

    if not config.embed_resources and resource_paths and not _has_key("resources"):
        lines.append("resources:")
        for r in resource_paths:
            lines.append(f"  - {_yaml_quote(r)}")

    # Strip any existing format block if present, then append our managed format block.
    filtered: list[str] = []
    skip_indented = False
    for ln in lines:
        if re.match(r"^format\s*:", ln):
            skip_indented = True
            continue
        if skip_indented:
            if ln.startswith((" ", "\t")):
                continue
            skip_indented = False
        filtered.append(ln)

    embed_val = "true" if config.embed_resources else "false"
    toc_val = "true" if config.toc else "false"
    num_val = "true" if config.number_sections else "false"

    filtered.extend(
        [
            "format:",
            "  html:",
            f"    html-math-method: {config.math_method}",
            f"    embed-resources: {embed_val}",
            f"    toc: {toc_val}",
            f"    toc-depth: {config.toc_depth}",
            f"    number-sections: {num_val}",
            f"    include-in-header: {config.header_filename}",
        ]
    )

    return "---\n" + "\n".join(filtered) + "\n---\n"


def postprocess_qmd(
    raw_md: str,
    *,
    callouts: dict[str, str],
    boxes: list[str],
    metadata: TexMetadata,
    config: QmdConfig | None = None,
    bib_paths: list[str] | None = None,
    resource_paths: list[str] | None = None,
) -> str:
    """Transform Pandoc's standalone markdown into a clean Quarto .qmd document."""
    cfg = config or QmdConfig()
    existing_yaml, body = _split_front_matter(raw_md)

    body = restore_eqrefs(body)
    body = restore_sentinels(body, callouts, boxes)
    body = normalize_display_math(body)
    body = normalize_part_headings(body)

    header = build_front_matter(
        existing_yaml,
        metadata,
        cfg,
        bib_paths=bib_paths,
        resource_paths=resource_paths,
    )
    return header + "\n" + body.lstrip("\n")
