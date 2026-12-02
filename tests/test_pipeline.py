"""End-to-end integration tests for the Lyx2Quarto pipeline and Dolphin service."""

from __future__ import annotations

from pathlib import Path
import re
import tempfile
import unittest

from lyx2quarto.dolphin import render_desktop_entry
from lyx2quarto.pipeline import ConversionOptions, convert_lyx


SAMPLE_LYX = r"""#LyX 2.5 created this file. For more info see https://www.lyx.org/
\lyxformat 643
\begin_document
\begin_header
\save_transient_properties true
\origin unavailable
\textclass article
\use_default_options true
\begin_modules
tcolorbox
\end_modules
\language portuguese
\inputencoding utf8
\use_package amsmath 1
\use_package amssymb 1
\end_header

\begin_body

\begin_layout Title
Teste Pipeline
\end_layout

\begin_layout Author
Autor Teste
\end_layout

\begin_layout Date
\begin_inset ERT
status open

\begin_layout Plain Layout


\backslash
today
\end_layout

\end_inset
\end_layout

\begin_layout Standard
\begin_inset CommandInset toc
LatexCommand tableofcontents

\end_inset
\end_layout

\begin_layout Section
Equações e Caixas
\end_layout

\begin_layout Standard
\begin_inset FormulaMacro
\newcommand{\ket}[1]{\left|#1\right\rangle }
\end_inset
Considere o vetor \begin_inset Formula $\bm{r}$
\end_inset
, o operador identidade \begin_inset Formula $\mathds{1}$
\end_inset
 e o estado \begin_inset Formula $\ket{\psi}$
\end_inset
:
\begin_inset Formula
\begin{equation}
\bm{p}=\mathds{1}\bm{\nabla}\psi.\label{eq:mom}
\end{equation}
\end_inset
Como mostrado na Eq. (\begin_inset CommandInset ref
LatexCommand ref
reference "eq:mom"
\end_inset
).
\end_layout

\begin_layout Standard
\begin_inset Flex Color Box
status open

\begin_layout Plain Layout
\begin_inset Argument 1
status open

\begin_layout Plain Layout
title=Nota Importante
\end_layout

\end_inset
\end_layout

\begin_layout Plain Layout
Conteúdo da caixa com \begin_inset Formula $\bm{\sigma}$
\end_inset
.
\end_layout

\end_inset
\end_layout

\begin_layout Standard
\begin_inset Box Boxed
position "t"
hor_pos "c"
has_inner_box 1
inner_pos "t"
use_parbox 0
use_makebox 0
width "100col%"
special "none"
height "1in"
height_special "totalheight"
thickness "0.4pt"
separation "3pt"
shadowsize "4pt"
framecolor "default"
backgroundcolor "none"
status open

\begin_layout Plain Layout
\align center
Fim da aula teste
\end_layout
\end_inset
\end_layout

\end_body
\end_document
"""


class TestPipelineEndToEnd(unittest.TestCase):
    def test_full_pipeline_synthetic_lyx(self) -> None:
        sample = SAMPLE_LYX
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            lyx_file = td_path / "sample.lyx"
            lyx_file.write_text(sample, encoding="utf-8")
            work_dir = td_path / "build"

            res = convert_lyx(
                ConversionOptions(
                    input_path=lyx_file,
                    work_dir=work_dir,
                    embed_resources=True,
                )
            )

            self.assertTrue(res.tex_path.is_file())
            self.assertTrue(res.cleaned_tex_path.is_file())
            self.assertTrue(res.qmd_path.is_file())
            self.assertTrue(res.html_path.is_file())

            cleaned = res.cleaned_tex_path.read_text(encoding="utf-8")
            self.assertNotIn(r"\bm", cleaned)
            self.assertNotIn(r"\mathds", cleaned)
            self.assertIn(r"\boldsymbol{r}", cleaned)
            self.assertIn(r"\unicode{x1D7D9}", cleaned)

            qmd = res.qmd_path.read_text(encoding="utf-8")
            self.assertIn(r"\eqref{eq:mom}", qmd)
            self.assertIn("callout-note", qmd)
            self.assertIn("Nota Importante", qmd)
            self.assertIn(".lyx-boxed", qmd)
            self.assertIn("Fim da aula teste", qmd)

            html = res.html_path.read_text(encoding="utf-8")
            self.assertIn('lang="pt"', html)
            self.assertIn("tags: 'ams'", html)
            cfg_idx = html.find("window.MathJax")
            loader_idx = html.find("mathjax@3")
            self.assertGreaterEqual(cfg_idx, 0)
            self.assertGreater(loader_idx, cfg_idx)
            self.assertIn("callout-note", html)
            self.assertIn("lyx-boxed", html)

    def test_dolphin_desktop_content(self) -> None:
        content = render_desktop_entry(Path("/opt/lyx2quarto/lyx2quarto.py"))
        self.assertIn("Type=Service", content)
        self.assertIn("X-KDE-ServiceTypes=KonqPopupMenu/Plugin", content)
        self.assertIn("X-KDE-Priority=TopLevel", content)
        self.assertIn("MimeType=application/x-lyx;", content)
        self.assertIn("Actions=ConvertToHTML;PublishToQuartoPub;", content)
        self.assertNotIn("X-KDE-Submenu", content)
        self.assertIn("Name=LyX to Quarto: Convert to HTML", content)
        self.assertIn("Name=LyX to Quarto: Convert & Publish to Quarto Pub", content)
        self.assertIn("--notify %f", content)
        self.assertIn("--publish --pause %f", content)
        self.assertNotIn("--hold", content)
        self.assertNotIn('"%f"', content)


if __name__ == "__main__":
    unittest.main()
