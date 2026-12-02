"""Unit tests for tex_cleaner and qmd_post."""

from __future__ import annotations

import unittest

from lyx2quarto.qmd_post import (
    QmdConfig,
    build_header_html,
    postprocess_qmd,
    restore_eqrefs,
    to_ascii_title,
    with_ascii_yaml_title,
)
from lyx2quarto.tex_cleaner import (
    TexMetadata,
    clean_mathjax_compat,
    clean_tex,
    convert_boxed_minipages,
    convert_lyx_macros,
    convert_tcolorboxes,
    find_matching_brace,
    replace_bm_with_boldsymbol,
    replace_mathds,
)


class TestTexCleaner(unittest.TestCase):
    def test_find_matching_brace_with_escaped_backslash(self) -> None:
        text = r"{a + b \\} + c"
        self.assertEqual(find_matching_brace(text, 0), 9)

    def test_replace_bm_all_forms_and_no_false_positive(self) -> None:
        tex = r"$\bm{x} + \bm{\hat{x}_{i}} + \bm\alpha + \bm y + \bmath{z}$"
        cleaned, count = replace_bm_with_boldsymbol(tex)
        self.assertEqual(count, 4)
        self.assertEqual(
            cleaned,
            r"$\boldsymbol{x} + \boldsymbol{\hat{x}_{i}} + \boldsymbol{\alpha} + \boldsymbol{y} + \bmath{z}$",
        )

    def test_replace_mathds_double_struck_one_and_others(self) -> None:
        tex = r"$\mathds{1} + \mathds 1 + \mathds{R} + \mathds{C}$"
        cleaned, count = replace_mathds(tex)
        self.assertEqual(count, 4)
        self.assertEqual(
            cleaned,
            r"$\unicode{x1D7D9} + \unicode{x1D7D9} + \mathbb{R} + \mathbb{C}$",
        )

    def test_convert_lyx_macros(self) -> None:
        tex = (
            r"\global\long\def\ket#1{\left|#1\right\rangle}%" + "\n"
            r"\global\long\def\ip#1#2{\langle#1|#2\rangle}" + "\n"
            r"\global\long\def\id{\unicode{x1D7D9}}"
        )
        cleaned, count = convert_lyx_macros(tex)
        self.assertEqual(count, 3)
        self.assertIn(r"\newcommand{\ket}[1]{\left|#1\right\rangle}", cleaned)
        self.assertIn(r"\newcommand{\ip}[2]{\langle#1|#2\rangle}", cleaned)
        self.assertIn(r"\newcommand{\id}{\unicode{x1D7D9}}", cleaned)

    def test_convert_tcolorboxes_with_title_and_math(self) -> None:
        tex = (
            "Before\n"
            "\\begin{tcolorbox}[colback=blue!5, title=Regra {Principal}, breakable]\n"
            "Energia $E = \\bm{p}^2/(2m)$.\n"
            "\\end{tcolorbox}\n"
            "After"
        )
        res = clean_tex(tex)
        self.assertEqual(res.callouts, {"0001": "Regra {Principal}"})
        self.assertIn("LYXTOQUARTOCALLOUTSTART0001", res.tex)
        self.assertIn("LYXTOQUARTOCALLOUTEND0001", res.tex)
        self.assertIn(r"\boldsymbol{p}", res.tex)
        self.assertNotIn("tcolorbox", res.tex)

    def test_convert_boxed_minipages(self) -> None:
        tex = (
            "\\noindent\\fbox{\\begin{minipage}[t]{1\\columnwidth - 2\\fboxsep}%\n"
            "\\begin{center}\n"
            "Fim da 1a aula\n"
            "\\par\\end{center}%\n"
            "\\end{minipage}}"
        )
        cleaned, boxes = convert_boxed_minipages(tex)
        self.assertEqual(boxes, ["Fim da 1a aula"])
        self.assertIn("LYXTOQUARTOBOXSTART0001", cleaned)
        self.assertIn("LYXTOQUARTOBOXEND0001", cleaned)
        self.assertNotIn(r"\fbox", cleaned)

    def test_clean_tex_boilerplate_preamble_and_metadata(self) -> None:
        tex = (
            "\\documentclass[portuges]{article}\n"
            "\\usepackage{babel}\n"
            "\\usepackage{bm}\n"
            "\\usepackage{dsfont}\n"
            "\\usepackage{amsmath,stackengine,graphicx,xcolor}\n"
            "\\stackMath\n"
            "\\NewDocumentCommand{\\strikematrix}{O{3} m O{red} m m m}{%\n"
            "  \\setbox0=\\hbox{$#6$}%\n"
            "}\n"
            "\\providecommand{\\tabularnewline}{\\\\}\n"
            "\\numberwithin{equation}{section}\n"
            "\\begin{document}\n"
            "\\title{Teste}\n"
            "\\date{\\today}\n"
            "\\maketitle\n"
            "\\tableofcontents{}\n"
            "\\pagebreak\n"
            "\\begin{lyxcode}\na = 1\n\\end{lyxcode}\n"
            "a & b\\tabularnewline\n"
            "\\includegraphics{imagens/fig1.pdf}\n"
            "\\end{document}\n"
        )
        res = clean_tex(tex, image_map={"imagens/fig1.pdf": "imagens/fig1.svg"})
        self.assertEqual(res.metadata.lang, "pt")
        self.assertTrue(res.metadata.has_today)
        self.assertTrue(res.metadata.eqs_within_sections)
        self.assertNotIn(r"\usepackage{bm}", res.tex)
        self.assertNotIn(r"\usepackage{dsfont}", res.tex)
        self.assertIn(r"\usepackage{amsmath,graphicx,xcolor}", res.tex)
        self.assertNotIn(r"\strikematrix", res.tex)
        self.assertNotIn(r"\stackMath", res.tex)
        self.assertNotIn(r"\tableofcontents", res.tex)
        self.assertNotIn(r"\date{\today}", res.tex)
        self.assertIn(r"\begin{verbatim}", res.tex)
        self.assertIn(r"a & b\\", res.tex)
        self.assertIn(r"\includegraphics{imagens/fig1.svg}", res.tex)

    def test_clean_mathjax_compat_hfill_protect_ensuremath(self) -> None:
        tex = (
            r"$k_{m}=1\hfill\omega_{m}=2$" + "\n"
            r"$a\hfill b + \hfillx$" + "\n"
            r"$n\protect\geq 1$" + "\n"
            r"$\ensuremath{\mathbf{r}_{1}}$" + "\n"
            r"$\mathbf{e}_{x},\text{\ensuremath{\mathbf{e}_{y}},\ensuremath{\mathbf{e}_{z}}}$"
        )
        cleaned, counts = clean_mathjax_compat(tex)
        self.assertEqual(counts["hfill_replaced"], 2)
        self.assertEqual(counts["protect_stripped"], 1)
        self.assertEqual(counts["ensuremath_unwrapped"], 3)
        self.assertIn(r"$k_{m}=1\qquad \omega_{m}=2$", cleaned)
        self.assertIn(r"$a\qquad b + \hfillx$", cleaned)
        self.assertIn(r"$n\geq 1$", cleaned)
        self.assertIn(r"${\mathbf{r}_{1}}$", cleaned)
        self.assertIn(r"\text{$\mathbf{e}_{y}$,$\mathbf{e}_{z}$}", cleaned)
        self.assertNotIn(r"\protect", cleaned)
        self.assertNotIn(r"\ensuremath", cleaned)


class TestQmdPost(unittest.TestCase):
    def test_postprocess_qmd_eqref_sentinels_parts_and_yaml(self) -> None:
        raw_md = (
            "---\n"
            "author: Bruno Amorim\n"
            "title: Notas\n"
            "---\n\n"
            "# Parte I\n\n"
            "### Secção 1\n\n"
            'Ver Eq. ([\\[eq:a_1\\]](#eq:a_1){reference-type="ref" reference="eq:a_1"}) '
            'e [\\[eq:b_2\\]](#eq:b_2){reference-type="eqref" reference="eq:b_2"} '
            'e Eq. [\\[eq:c_3\\]](#eq:c_3){reference-type="ref" reference="eq:c_3"}.\n\n'
            "LYXTOQUARTOCALLOUTSTART0001\n\n"
            'Texto com "citação"\n\n'
            "LYXTOQUARTOCALLOUTEND0001\n\n"
            "LYXTOQUARTOBOXSTART0001\n\n"
            "Fim da 1a aula\n\n"
            "LYXTOQUARTOBOXEND0001\n"
        )
        meta = TexMetadata(lang="pt", has_today=True, bibliographies=["refs.bib"])
        out = postprocess_qmd(
            raw_md,
            callouts={"0001": 'Caixa "1" com $\\delta$'},
            boxes=["Fim da 1a aula"],
            metadata=meta,
            config=QmdConfig(math_method="mathjax", embed_resources=True, toc=True),
        )
        self.assertIn("lang: pt", out)
        self.assertIn("date: today", out)
        self.assertIn('bibliography: "refs.bib"', out)
        self.assertIn("html-math-method: mathjax", out)
        self.assertIn("embed-resources: true", out)
        self.assertIn(r"$\eqref{eq:a_1}$", out)
        self.assertIn(r"$\eqref{eq:b_2}$", out)
        self.assertIn(r"$\ref{eq:c_3}$", out)
        self.assertIn('::: {.callout-note title="Caixa \\"1\\" com $\\delta$"}', out)
        self.assertIn("::: {.lyx-boxed}", out)
        # H3 shifted to H2 because H1 (# Parte I) exists without H2
        self.assertIn("\n## Secção 1\n", out)

    def test_header_html_contains_ams_tags(self) -> None:
        hdr = build_header_html("mathjax")
        self.assertIn("tags: 'ams'", hdr)
        self.assertIn(".lyx-boxed", hdr)

    def test_restore_eqrefs_no_catastrophic_backtracking(self) -> None:
        import time

        evil = "[" + (r"\hat{H} + \boldsymbol{p} + " * 50) + "no closing href"
        t0 = time.monotonic()
        out = restore_eqrefs(evil)
        elapsed = time.monotonic() - t0
        self.assertEqual(out, evil)
        self.assertLess(elapsed, 0.1)

    def test_to_ascii_title_and_yaml_replacement(self) -> None:
        self.assertEqual(
            to_ascii_title("Ondas e Meios contínuos: notas das aulas"),
            "Ondas e Meios continuos: notas das aulas",
        )
        self.assertEqual(
            to_ascii_title("Mecânica Quântica II: notas das aulas"),
            "Mecanica Quantica II: notas das aulas",
        )

        qmd_multiline = (
            "---\n"
            "author: Bruno Amorim\n"
            'title: "Ondas e Meios contínuos:\n'
            '  notas das aulas"\n'
            "lang: pt\n"
            "---\n\nBody\n"
        )
        out = with_ascii_yaml_title(qmd_multiline, fallback_stem="fallback")
        self.assertIn('title: "Ondas e Meios continuos: notas das aulas"', out)
        self.assertIn("author: Bruno Amorim", out)
        self.assertIn("lang: pt", out)
        self.assertTrue(out.endswith("\nBody\n"))

        qmd_no_title = "---\nlang: pt\n---\n\nBody\n"
        out2 = with_ascii_yaml_title(qmd_no_title, fallback_stem="Lição_1")
        self.assertIn('title: "Licao_1"', out2)

    def test_resources_emitted_only_when_not_embedded(self) -> None:
        raw_md = "---\ntitle: Teste\n---\n\n![](imagens/fig.svg)\n"
        meta = TexMetadata()
        out_non_embed = postprocess_qmd(
            raw_md,
            callouts={},
            boxes=[],
            metadata=meta,
            config=QmdConfig(embed_resources=False),
            resource_paths=["imagens/fig.svg"],
        )
        self.assertIn('\nresources:\n  - "imagens/fig.svg"', out_non_embed)

        out_embed = postprocess_qmd(
            raw_md,
            callouts={},
            boxes=[],
            metadata=meta,
            config=QmdConfig(embed_resources=True),
            resource_paths=["imagens/fig.svg"],
        )
        self.assertNotIn("\nresources:", out_embed)


if __name__ == "__main__":
    unittest.main()
