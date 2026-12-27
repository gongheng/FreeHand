"""The page's math: TeX the model writes between dollars or brackets is set as math by md.js itself (no library),
what it cannot set stays as its source, and dollars that are prices or shell variables stay as they are written."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
import shutil
import subprocess
from pathlib import Path

import pytest

from freehand import server

MD = Path(server.__file__).parent / "web" / "md.js"
ICONS = MD.with_name("file-icons.js")     # loaded before md.js, as the page does


def markdown(source: str) -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    js = (f"const fs=require('fs'), vm=require('vm'); const ctx={{}}; "
          f"vm.runInNewContext(fs.readFileSync({str(ICONS)!r}, 'utf8') + ';\\n' "
          f"+ fs.readFileSync({str(MD)!r}, 'utf8'), ctx); "
          f"process.stdout.write(ctx.markdown({json.dumps(source)}));")
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True, encoding="utf-8", timeout=10)
    assert out.returncode == 0, out.stderr
    return out.stdout


@pytest.mark.parametrize("source, wanted", [
    ("$x^2$", '<msup><mi>x</mi><mn>2</mn></msup>'),
    (r"\(\alpha\)", '<mi>α</mi>'),
    (r"$$\frac{a}{b}$$", '<mfrac><mrow><mi>a</mi></mrow><mrow><mi>b</mi></mrow></mfrac>'),
    (r"\[\sqrt{2}\]", '<msqrt><mrow><mn>2</mn></mrow></msqrt>'),
    ("$$\na = b\n\\\\\nc\n$$", '<mtable'),
    ("a $x_i^2$ b", '<msubsup><mi>x</mi><mi>i</mi><mn>2</mn></msubsup>'),
    (r"$\mathbb{R}^n$", '<msup><mrow><mi mathvariant="normal">ℝ</mi></mrow><mi>n</mi></msup>'),
    (r"$\sqrt[3]{x}$", '<mroot><mrow><mi>x</mi></mrow><mrow><mn>3</mn></mrow></mroot>'),
    (r"$$\sum_{i=1}^{n} x_i$$", '<munderover>'),
    (r"$\sum_{i=1}^{n} x_i$", '<msubsup>'),
    (r"$\sum\limits_{i=1}^n x_i$", '<munderover><mo movablelimits="false"'),
    (r"$\displaystyle\sum_{i=1}^n x_i$", '<munderover>'),
    (r"$$\textstyle\sum_{i=1}^n x_i$$", '<msubsup>'),
    (r"$$\sum\nolimits_{i=1}^{n} x_i$$", '<msubsup>'),
    (r"$$\int_0^1 x\,dx$$", '<msubsup>'),
    (r"$$\int\limits_0^1 x\,dx$$", '<munderover>'),
    (r"$\binom{n}{k}$", '<mfrac linethickness="0">'),
    (r"$\overline{AB}$", '<mover'),
    (r"$\underline{AB}$", '<munder'),
    (r"$\vec{x} + \hat{y}$", '<mo stretchy="true">→</mo>'),
    (r"$$\lim_{x\to 0}\frac{\sin x}{x}=1$$", '<munder>'),
    (r"$\overset{!}{=} \underset{n}{x}$", '<munder><mrow><mi>x</mi></mrow>'),
    (r"$\mathbf{x} \mathrm{d}x$", 'class="m-mathbf"'),
    (r"$\mathcal{L}$", '<mi mathvariant="normal">ℒ</mi>'),
    (r"$\mathfrak{g}$", '<mi mathvariant="normal">𝔤</mi>'),
    (r"$$\sum_{\substack{i=1\\j>0}}^n x$$", '<mtable'),
    (r"$\underbrace{x+y}_{n}$", '<munder><munder'),
    (r"$x \in \mathbb{R}$", '<mo>∈</mo>'),
    (r"$x'' + y'$", '<msup><mi>x</mi><mo>′′</mo></msup>'),
    (r"$\frac12$", '<mfrac><mn>1</mn><mn>2</mn></mfrac>'),
    (r"$x^12$", '<msup><mi>x</mi><mn>1</mn></msup><mn>2</mn>'),
    (r"$\text{<script>}$", '<mtext>&lt;script&gt;</mtext>'),
    (r"$\text{if } x > 0$", '<mtext>if </mtext>'),
    (r"$\text{50\% and \$5}$", '<mtext>50% and $5</mtext>'),
    (r"$\left\{\frac{a}{b}\right.$", '<mo stretchy="true" fence="true">{</mo>'),
    ("Inline \\(x +\ny\\) and \\[z^2\\] end", '<span class="math display"'),
])
def test_math_is_native_mathml_without_a_library(source, wanted):
    out = markdown(source)
    assert wanted in out
    assert "m-src" not in out
    for part in re.findall(r"<math\b.*?</math>", out, re.S):
        root = ET.fromstring(part)
        assert root.tag == "{http://www.w3.org/1998/Math/MathML}math"
        assert root.find(".//{*}annotation").attrib == {"encoding": "application/x-tex"}
        assert all(node.tag.startswith("{http://www.w3.org/1998/Math/MathML}") for node in root.iter())


@pytest.mark.parametrize("env", ["matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix",
                                 "cases", "aligned", "align*", "split", "array"])
def test_environments_have_real_rows_cells_and_alignment(env):
    spec = "{lr}" if env == "array" else ""
    source = rf"\begin{{{env}}}{spec}a & b \\ c & d\end{{{env}}}"
    out = markdown("$$" + source + "$$")
    assert "m-src" not in out
    root = ET.fromstring(re.search(r"<math\b.*?</math>", out, re.S)[0])
    rows = root.findall(".//{*}mtr")
    assert len(rows) == 2
    assert all(len(row.findall("{*}mtd")) == 2 for row in rows)
    assert root.find(".//{*}annotation").text == source
    alignment = root.find(".//{*}mtable").get("columnalign")
    if env in ("aligned", "align*", "split"):
        assert alignment == "right left"
    elif env == "cases":
        assert alignment == "left left"
    elif env == "array":
        assert alignment == "left right"


@pytest.mark.parametrize("source", [
    r"\unknownmacro{x}", r"\frac{a}", r"x_{", r"x^", r"x_a_b", r"\left(x",
    r"\begin{matrix}a&b\end{cases}", r"\begin{matrix}x", r"\begin{document}x\end{document}",
    r"\href{javascript:alert(1)}{x}", r"\htmlClass{evil}{x}", r"\input{/etc/passwd}",
    r"\newcommand{\x}{boom}\x", r"\constructor{x}", "{" * 100 + "x" + "}" * 100,
    r"\sqrt" * 100 + "x", "x" * 12001, r"\begin{matrix}" + "&" * 100 + r"\end{matrix}",
])
def test_unsupported_malformed_and_oversized_tex_remains_escaped_source(source):
    out = markdown("$$" + source + "$$")
    assert 'class="math display m-src"' in out
    assert "<math" not in out
    assert "<script" not in out


def test_latex_code_is_highlighted_not_rendered_and_source_survives():
    source = r"\section{Related Work}" + "\n" + r"$\frac{x}{y}$ % source"
    out = markdown("```latex\n" + source + "\n```")
    assert "<math" not in out
    assert '<span class="t-k">\\section</span>' in out
    assert '<span class="t-c">% source</span>' in out
    out = markdown(r"$\text{\<img src=x onerror=alert(1)>}$")
    assert "<img" not in out
    assert "&lt;img" in out


def test_delimiters_do_not_cross_code_or_eat_markdown_and_comments_end_at_newline():
    out = markdown("before\n" + r"\(x +" + "\n" + r"y\)" + "\nafter")
    assert "before<br>" in out and "<br>after" in out
    assert "<br>" not in re.search(r"<math\b.*?</math>", out, re.S)[0]
    assert "<mo>+</mo>" in out
    out = markdown("$$x % hidden\n+ y$$")
    assert "<mi>y</mi>" in out
    assert '<br>' not in out
    out = markdown("https://example.test/a\nnext")
    assert 'href="https://example.test/a"' in out and '</a><br>next' in out


@pytest.mark.parametrize("source", [
    "costs $5 or $10",
    "echo $HOME and $PATH",
    "price: $5, tax $1.20.",
    "$3.50$ each",
    "`$x$` in code",
    "run `echo $$` for the pid",
    r"\$x\$ and \$5",
    r"\$$x^2$$",
    "an unfinished $x^2",
    "pay $5, then $10",
    "$5,$6 and $7",
    "cost is $5-$10",
    "$AU/$NZ rates",
    "set $a, $b and $c",
    "run $x; then $y",
    "got $20! and $30!",
    "$10 (was $12)",
    "$PATH:$HOME",
    "echo $a/$b",
    "$(pwd) and $(date)",
    "$f$(x) and the $n$th",
    "```latex\n$\\frac{x}{y}$\n```",

])
def test_dollars_that_are_not_math_stay_as_written(source):
    html = markdown(source)
    assert "math" not in html
    assert "$" in html


def test_math_style_is_scoped_to_its_group():
    out = markdown(r"$\sum_i^n + {\displaystyle\sum_i^n} + \sum_i^n$")
    assert out.count("<msubsup>") == 2
    assert out.count("<munderover>") == 1


def math_of(source: str) -> str:
    """The MathML alone, without the TeX kept beside it for copying."""
    out = markdown(source)
    assert "m-src" not in out, out
    return re.sub(r"<annotation.*?</annotation>| title=\"[^\"]*\"", "", out, flags=re.S)


@pytest.mark.parametrize("source", [
    "$f(x)$", "$O(n)$", "$f'(x)$", "$(a, b)$", "$[a, b]$", "$x, y, z$", "$-x$", "$x!$", "$(a-b)/c$", "$0$",
])
def test_a_short_formula_needs_no_operator_to_be_math(source):
    out = markdown(f"so {source} holds")
    assert out.count("<math") == 1 and "$" not in math_of(f"so {source} holds")


@pytest.mark.parametrize("source, wanted", [
    (r"$\lvert x \rvert + \lVert v \rVert_2$", '<mo form="prefix" stretchy="false">|</mo><mi>x</mi>'
     '<mo form="postfix" stretchy="false">|</mo><mo>+</mo><mo form="prefix" stretchy="false">‖</mo>'),
    (r"$\left| x \right|$", '<mo stretchy="true" fence="true">|</mo>'),       # was drawn as the norm's ‖
    (r"$\left\| x \right\|$", '<mo stretchy="true" fence="true">‖</mo>'),
    (r"$\left< u, v \right>$", '<mo stretchy="true" fence="true">⟨</mo>'),
    (r"$f'^2$", "<msup><mi>f</mi><mrow><mo>′</mo><mn>2</mn></mrow></msup>"),
    (r"$A'^\top$", '<msup><mi>A</mi><mrow><mo>′</mo><mo lspace="0" rspace="0">⊤</mo></mrow></msup>'),
    (r"$$x = 1 \tag{1}$$", '<mn>1</mn><mspace width="2em"></mspace><mtext>(1)</mtext>'),
    (r"$$x = 1 \nonumber \label{eq:1}$$", "<mrow><mi>x</mi><mo>=</mo><mn>1</mn></mrow></semantics>"),
    (r"$\operatorname{arg\,max}_x$", "<msub><mo>arg\u2009max</mo><mi>x</mi></msub>"),
    (r"$\text{a\,b}$", "<mtext>a\u2009b</mtext>"),
    (r"$\cfrac{1}{x}$", '<mstyle displaystyle="true"><mfrac>'),
    (r"$\boxed{x}$", '<mrow class="m-boxed">'),
    (r"$\phantom{x}^2$", "<msup><mphantom>"),
    (r"$a \not\subset b \not= c \not\vdash d$", "<mo>⊄</mo><mi>b</mi><mo>≠</mo><mi>c</mi><mo>⊬</mo>"),
    (r"$a \not\ll b$", "<mo>≪\u0338</mo>"),
    (r"$\nexists x, a \nmid b, a \preceq b, a \triangleq b, a \coloneqq b$", "<mo>∄</mo>"),
    (r"$a \longrightarrow b \hookrightarrow c \impliedby d$", "<mo>⟶</mo><mi>b</mi><mo>↪</mo><mi>c</mi><mo>⟸</mo>"),
    (r"$a^\dagger \odot b$", "<mo>†</mo></msup><mo>⊙</mo>"),
    (r"$a \xrightarrow{f} b$", '<mover><mi mathvariant="normal">⟶</mi><mrow><mi>f</mi></mrow></mover>'),
    (r"$a \xLeftarrow[g]{h} b$", '<munderover><mi mathvariant="normal">⟸</mi><mrow><mi>g</mi></mrow><mrow><mi>h</mi>'),
    (r"$\widehat{abc}$", '<mo stretchy="true">\u0302</mo>'),
    (r"$\overline{x+y}$", '<mo stretchy="true">‾</mo>'),
    (r"$\overrightarrow{AB}$", '<mo stretchy="true">\u20d7</mo>'),
    (r"$\mathbb{1}_A + \mathbb{R}$", "<mn>𝟙</mn>"),
    (r"$\sqrt[a[0]]{x}$", '<mroot><mrow><mi>x</mi></mrow><mrow><mi>a</mi><mo stretchy="false">[</mo><mn>0</mn>'),
    (r"$a \equiv b \pmod{n}$", '<mspace width=".444em"></mspace><mo>(</mo><mi>mod</mi><mspace width=".333em">'),
    (r"$$\begin{dcases}1&x\\2&y\end{dcases}$$", '<mtd class="m-left"><mstyle displaystyle="true">'),
    (r"$$\begin{multline}a\\b\\c\end{multline}$$", '<mtd class="m-left"><mrow><mi>a</mi></mrow></mtd></mtr><mtr>'
     '<mtd class="m-center"><mrow><mi>b</mi></mrow></mtd></mtr><mtr><mtd class="m-right">'),
    (r"$$\begin{eqnarray}a&=&1\end{eqnarray}$$",
     '<mtd class="m-right"><mrow><mi>a</mi></mrow></mtd><mtd class="m-center">'),
])
def test_common_tex_is_set_rather_than_left_as_source(source, wanted):
    assert wanted in math_of(source)


@pytest.mark.parametrize("source", [
    r"${a \over b}$", r"$\color{red} x$", r"$\cancel{x}$", r"${\bf x}$", r"$\not{x+y}$", r"$\not$",
    r"$\tag{\frac12}$", r"$f^2'$", r"$\sqrt[a[0]{x}$", r"$\begin{array}{c||x}1\end{array}$",
])
def test_tex_outside_the_subset_is_still_shown_as_its_source(source):
    out = markdown(source)
    assert "m-src" in out and "<math" not in out


def test_row_spacing_and_dollars_in_text_are_not_printed():
    out = math_of(r"$$\begin{aligned}a &= 1 \\[6pt] b &= 2 \\* c &= 3\end{aligned}$$")
    assert "6pt" not in out and out.count("<mtr>") == 3
    assert '<mtd class="m-right"><mrow><mi>b</mi></mrow></mtd>' in out
    out = math_of(r"$$\begin{cases} 1 & \text{if $x > 0$} \\ 0 & \text{otherwise}\end{cases}$$")
    assert "<mtext>if </mtext><mrow><mi>x</mi><mo>&gt;</mo><mn>0</mn></mrow>" in out and "$" not in out
    assert "<mtext>otherwise</mtext>" in out


def test_array_rules_follow_the_column_spec_and_hline():
    out = math_of(r"$$\begin{array}{c|c}\hline 1&2\\\hline 3&4\\\hline\end{array}$$")
    cells = re.findall(r'<mtd class="([^"]*)">', out)
    assert cells == ["m-center m-rule-t", "m-center m-rule-l m-rule-t",
                     "m-center m-rule-t m-rule-b", "m-center m-rule-l m-rule-t m-rule-b"]
    assert "hline" not in out and "|" not in out
    assert 'class="m-center m-rule-l m-rule-r"' in math_of(r"$$\begin{array}{|c|}1\end{array}$$")


def test_a_bar_in_table_math_is_not_a_column_edge_and_a_norm_stays_a_norm():
    out = math_of("| a | b |\n|---|---|\n| $|x|$ | $P(A | B)$ |\n| $\\|x\\|$ | `a | b` and c \\| d |")
    rows = re.findall(r"<tr>(.*?)</tr>", out, re.S)
    assert [row.count("<td>") for row in rows[1:]] == [2, 2]
    assert "<mo>|</mo><mi>x</mi><mo>|</mo>" in rows[1] and "<mi>A</mi><mo>|</mo><mi>B</mi>" in rows[1]
    assert "<mo>‖</mo><mi>x</mi><mo>‖</mo>" in rows[2]
    assert "<code>a | b</code> and c | d</td>" in rows[2]
    prices = markdown("| item | cost |\n|---|---|\n| tea $5 | cake $7 |")       # dollars that are not math
    assert "<td>tea $5</td><td>cake $7</td>" in prices


def test_display_math_in_a_list_item_and_before_punctuation():
    out = math_of("- First item:\n  $$\n  E = mc^2\n  $$\n  and more\n- Second")
    assert out.count("<li>") == 2 and "$" not in out
    assert re.search(r'<li>First item:<div class="math display"><math.*</math></div>', out, re.S)
    assert "and more</li><li>Second</li>" in out.replace("<p>", "").replace("</p>", "")
    out = math_of("so:\n$$\n- x + y\n$$.\nnext")
    assert "<li>" not in out and "$" not in out
    assert "<mo>−</mo><mi>x</mi><mo>+</mo><mi>y</mi>" in out
    assert "<mn>1</mn>" in math_of(r"so $$a = 1 \\$$ holds")                    # \\ before the close escapes nothing


def test_a_numbered_environment_needs_no_dollars_but_only_on_its_own_lines():
    out = math_of("Then:\n\n\\begin{equation}\nx = 1\n\\end{equation}\n\nafter")
    assert '<div class="math display"><math' in out and "<p>after</p>" in out and "begin" not in out
    assert "<mtr>" in math_of("\\begin{align}\na &= 1 \\\\\nb &= 2\n\\end{align}")
    assert "<math" not in markdown(r"write \begin{equation} to open one")
    assert "<math" not in markdown("\\begin{equation}\nx = 1")                   # still streaming: no close yet
    assert "<math" not in markdown("```latex\n\\begin{equation}\nx = 1\n\\end{equation}\n```")

