"""4-stage conversion pipeline: .lyx -> .tex -> cleaned .tex -> .qmd -> .html."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .qmd_post import (
    HEADER_FILENAME,
    QmdConfig,
    build_header_html,
    postprocess_qmd,
    with_ascii_yaml_title,
)
from .tex_cleaner import clean_tex, extract_metadata


class PipelineError(RuntimeError):
    """Raised when one of the external tools or pipeline stages fails."""


@dataclass
class ConversionOptions:
    """Options controlling the LyX-to-Quarto conversion pipeline."""

    input_path: Path
    output_path: Path | None = None
    work_dir: Path | None = None
    stem: str | None = None
    keep_temp: bool = False
    math_method: str = "mathjax"
    embed_resources: bool | None = None
    toc: bool = True
    lyx_format: str = "pdflatex"
    publish: bool = False
    verbose: bool = False


@dataclass
class ConversionResult:
    """Artifacts and diagnostics produced by a pipeline run."""

    html_path: Path
    qmd_path: Path
    tex_path: Path
    cleaned_tex_path: Path
    work_dir: Path
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)


_FALLBACK_TOOL_PATHS: dict[str, tuple[str, ...]] = {
    "lyx": ("/Applications/LyX.app/Contents/MacOS/lyx",),
    "quarto": ("/usr/local/bin/quarto", "/opt/homebrew/bin/quarto"),
    "pandoc": ("/usr/local/bin/pandoc", "/opt/homebrew/bin/pandoc"),
    "pdftocairo": ("/opt/homebrew/bin/pdftocairo", "/usr/local/bin/pdftocairo"),
}


def find_tool(name: str) -> str | None:
    """Locate an executable on PATH or in standard macOS/Linux bundle locations."""
    found = shutil.which(name)
    if found:
        return found
    for candidate in _FALLBACK_TOOL_PATHS.get(name, ()):
        p = Path(candidate)
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def _require_tool(name: str) -> str:
    path = find_tool(name)
    if not path:
        raise PipelineError(f"Required tool '{name}' was not found on PATH.")
    return path


def _run_cmd(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    stage: str,
    verbose: bool = False,
    interactive: bool = False,
) -> subprocess.CompletedProcess[str]:
    if verbose:
        print(f"[{stage}] Running: {' '.join(cmd)}")
    if interactive:
        proc = subprocess.run(cmd, cwd=cwd, text=True)
        if proc.returncode != 0:
            raise PipelineError(f"{stage} failed with exit code {proc.returncode}.")
        return subprocess.CompletedProcess(cmd, proc.returncode, "", "")

    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if verbose and proc.stdout.strip():
        print(proc.stdout.strip())
    if proc.returncode != 0:
        details = (proc.stderr or proc.stdout or "").strip()
        raise PipelineError(
            f"{stage} failed (exit {proc.returncode})"
            + (f":\n{details}" if details else ".")
        )
    return proc


def _resolve_asset(raw_path: str, source_dir: Path) -> Path | None:
    p = Path(raw_path)
    candidates = [p] if p.is_absolute() else [source_dir / p]
    if not p.suffix:
        base = candidates[0]
        candidates = [base.with_suffix(ext) for ext in (".pdf", ".svg", ".png", ".jpg", ".jpeg")]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _stage_assets(
    raw_tex: str,
    source_dir: Path,
    work_dir: Path,
    *,
    verbose: bool = False,
) -> tuple[dict[str, str], list[str], list[str]]:
    """Copy or convert images and bibliographies into work_dir."""
    meta = extract_metadata(raw_tex)
    image_map: dict[str, str] = {}
    warnings: list[str] = []
    staged_bibs: list[str] = []

    pdftocairo = find_tool("pdftocairo")

    for raw_img in dict.fromkeys(meta.image_paths):
        resolved = _resolve_asset(raw_img, source_dir)
        if resolved is None:
            warnings.append(f"Referenced image not found: {raw_img}")
            continue

        raw_p = Path(raw_img)
        rel_target = Path(raw_p.name) if raw_p.is_absolute() else raw_p
        if not rel_target.suffix:
            rel_target = rel_target.with_suffix(resolved.suffix)

        if resolved.suffix.lower() == ".pdf":
            svg_rel = rel_target.with_suffix(".svg")
            dst_svg = work_dir / svg_rel
            dst_svg.parent.mkdir(parents=True, exist_ok=True)
            if pdftocairo:
                _run_cmd(
                    [pdftocairo, "-svg", str(resolved), str(dst_svg)],
                    stage="PDF->SVG",
                    verbose=verbose,
                )
                image_map[raw_img] = svg_rel.as_posix()
            else:
                warnings.append(
                    f"pdftocairo not installed; cannot convert PDF image '{raw_img}' to SVG."
                )
        else:
            dst_img = work_dir / rel_target
            dst_img.parent.mkdir(parents=True, exist_ok=True)
            if resolved.resolve() != dst_img.resolve():
                shutil.copy2(resolved, dst_img)
            image_map[raw_img] = rel_target.as_posix()

    for raw_bib in meta.bibliographies:
        bib_src = Path(raw_bib) if Path(raw_bib).is_absolute() else source_dir / raw_bib
        if not bib_src.is_file():
            warnings.append(f"Referenced bibliography not found: {raw_bib}")
            continue
        rel_bib = Path(bib_src.name) if Path(raw_bib).is_absolute() else Path(raw_bib)
        dst_bib = work_dir / rel_bib
        dst_bib.parent.mkdir(parents=True, exist_ok=True)
        if bib_src.resolve() != dst_bib.resolve():
            shutil.copy2(bib_src, dst_bib)
        staged_bibs.append(rel_bib.as_posix())

    return image_map, staged_bibs, warnings


def _ensure_mathjax_config_order(html_path: Path) -> None:
    """Guarantee window.MathJax config script appears before the MathJax loader script."""
    if not html_path.is_file():
        return
    html = html_path.read_text(encoding="utf-8")
    cfg_match = re.search(
        r"<script>\s*window\.MathJax\s*=\s*\{.*?\};\s*</script>",
        html,
        flags=re.DOTALL,
    )
    loader_match = re.search(
        r"<script\b[^>]*>(?=[\s\S]{0,600}mathjax)|<script[^>]*src=\"[^\"]*mathjax[^\"]*\"[^>]*>",
        html,
        flags=re.IGNORECASE,
    )
    if cfg_match and loader_match and cfg_match.start() > loader_match.start():
        cfg_block = cfg_match.group(0)
        html_wo_cfg = html[: cfg_match.start()] + html[cfg_match.end() :]
        loader_again = re.search(
            r"<script\b[^>]*>(?=[\s\S]{0,600}mathjax)|<script[^>]*src=\"[^\"]*mathjax[^\"]*\"[^>]*>",
            html_wo_cfg,
            flags=re.IGNORECASE,
        )
        if loader_again:
            fixed = (
                html_wo_cfg[: loader_again.start()]
                + cfg_block
                + "\n"
                + html_wo_cfg[loader_again.start() :]
            )
            html_path.write_text(fixed, encoding="utf-8")


def convert_lyx(options: ConversionOptions) -> ConversionResult:
    """Execute the full LyX -> TeX -> cleaned TeX -> QMD -> Quarto HTML pipeline."""
    input_lyx = options.input_path.expanduser().resolve()
    if not input_lyx.is_file():
        raise PipelineError(f"Input .lyx file not found: {input_lyx}")

    lyx_bin = _require_tool("lyx")
    pandoc_bin = _require_tool("pandoc")
    quarto_bin = _require_tool("quarto")

    stem = options.stem or input_lyx.stem
    embed_resources = (
        options.embed_resources
        if options.embed_resources is not None
        else (not options.publish)
    )

    temp_dir_obj: tempfile.TemporaryDirectory[str] | None = None
    if options.work_dir is not None:
        work_dir = options.work_dir.expanduser().resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
        cleanup_work_dir = False
    elif options.publish:
        work_dir = (input_lyx.parent / ".lyx2quarto" / stem).resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
        cleanup_work_dir = False
    elif options.keep_temp:
        work_dir = (input_lyx.parent / f"{stem}_lyx2quarto").resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
        cleanup_work_dir = False
    else:
        temp_dir_obj = tempfile.TemporaryDirectory(prefix="lyx2quarto_")
        work_dir = Path(temp_dir_obj.name).resolve()
        cleanup_work_dir = True

    raw_tex_path = work_dir / f"{stem}.tex"
    cleaned_tex_path = work_dir / f"{stem}.cleaned.tex"
    raw_qmd_path = work_dir / f"{stem}.raw.qmd"
    qmd_path = work_dir / f"{stem}.qmd"
    header_path = work_dir / HEADER_FILENAME
    work_html_path = work_dir / f"{stem}.html"

    try:
        # Stage 1: .lyx -> .tex via LyX
        _run_cmd(
            [lyx_bin, "-f", "all", "-E", options.lyx_format, str(raw_tex_path), str(input_lyx)],
            stage="Stage 1 (LyX export)",
            verbose=options.verbose,
        )
        if not raw_tex_path.is_file():
            raise PipelineError(f"LyX did not create expected .tex file: {raw_tex_path}")

        raw_tex = raw_tex_path.read_text(encoding="utf-8")

        # Stage assets (PDF -> SVG, raster images, .bib)
        image_map, staged_bibs, warnings = _stage_assets(
            raw_tex, input_lyx.parent, work_dir, verbose=options.verbose
        )

        # Stage 2: Clean .tex
        clean_res = clean_tex(raw_tex, image_map=image_map)
        cleaned_tex_path.write_text(clean_res.tex, encoding="utf-8")

        # Stage 3: cleaned .tex -> .qmd via Pandoc + post-processing
        _run_cmd(
            [
                pandoc_bin,
                str(cleaned_tex_path),
                "--from=latex",
                "--to=markdown",
                "--standalone",
                "--wrap=none",
                "-o",
                str(raw_qmd_path),
            ],
            cwd=work_dir,
            stage="Stage 3 (Pandoc)",
            verbose=options.verbose,
        )
        raw_md = raw_qmd_path.read_text(encoding="utf-8")

        header_path.write_text(
            build_header_html(options.math_method),
            encoding="utf-8",
        )
        qmd_cfg = QmdConfig(
            math_method=options.math_method,
            embed_resources=embed_resources,
            toc=options.toc,
            header_filename=HEADER_FILENAME,
        )
        final_qmd = postprocess_qmd(
            raw_md,
            callouts=clean_res.callouts,
            boxes=clean_res.boxes,
            metadata=clean_res.metadata,
            config=qmd_cfg,
            bib_paths=staged_bibs,
            resource_paths=list(dict.fromkeys(image_map.values())),
        )
        qmd_path.write_text(final_qmd, encoding="utf-8")

        # Stage 4: .qmd -> .html via Quarto
        _run_cmd(
            [quarto_bin, "render", qmd_path.name, "--to", "html"],
            cwd=work_dir,
            stage="Stage 4 (Quarto render)",
            verbose=options.verbose,
        )
        if not work_html_path.is_file():
            raise PipelineError(f"Quarto did not create expected HTML: {work_html_path}")

        if options.math_method == "mathjax":
            _ensure_mathjax_config_order(work_html_path)

        # Copy final HTML to target output path if needed
        if options.output_path is not None:
            out_p = options.output_path.expanduser().resolve()
            if out_p.exists() and out_p.is_dir():
                final_html_path = out_p / f"{stem}.html"
            else:
                out_p.parent.mkdir(parents=True, exist_ok=True)
                final_html_path = out_p
        elif options.work_dir is not None or options.publish:
            final_html_path = work_html_path
        else:
            final_html_path = (input_lyx.parent / f"{stem}.html").resolve()

        if final_html_path.resolve() != work_html_path.resolve():
            shutil.copy2(work_html_path, final_html_path)
            if not embed_resources:
                src_files = work_dir / f"{stem}_files"
                dst_files = final_html_path.parent / f"{final_html_path.stem}_files"
                if src_files.is_dir():
                    if dst_files.exists():
                        shutil.rmtree(dst_files)
                    shutil.copytree(src_files, dst_files)

        if options.publish:
            # Temporarily swap title in .qmd to ASCII so `quarto publish` suggests
            # an ASCII-safe URL slug while keeping the rendered HTML title accented.
            original_qmd = qmd_path.read_text(encoding="utf-8")
            qmd_path.write_text(
                with_ascii_yaml_title(original_qmd, fallback_stem=stem),
                encoding="utf-8",
            )
            try:
                _run_cmd(
                    [quarto_bin, "publish", "quarto-pub", "--no-render", qmd_path.name],
                    cwd=work_dir,
                    stage="Quarto Pub",
                    verbose=options.verbose,
                    interactive=True,
                )
            finally:
                qmd_path.write_text(original_qmd, encoding="utf-8")

        return ConversionResult(
            html_path=final_html_path,
            qmd_path=qmd_path,
            tex_path=raw_tex_path,
            cleaned_tex_path=cleaned_tex_path,
            work_dir=work_dir,
            warnings=warnings,
            stats=clean_res.metadata.stats,
        )
    finally:
        if cleanup_work_dir and temp_dir_obj is not None:
            temp_dir_obj.cleanup()
