"""The small text parsers of the HTML, PDF and .docx simulators: CSS declarations and at-rules, selector parts, the
`font` shorthand, the @page size, dot leaders, lengths and the summary row of a table. Each stays fast on a long input
(a long run of blanks, digits or dots used to take quadratic time).

Written as stories (mockkit): Given / When / Then."""
import time

import pytest
from mockkit.story import feature

from textract_simulator.core.emit import _is_summary
from textract_simulator.formats.docx.reader import _css_len, _tw
from textract_simulator.formats.html import (
    _AT_RULE,
    _MEDIA,
    _OPEN,
    _OPEN_OR_END,
    _Builder,
    _compute,
    _cut_at_rules,
    _decls,
    _El,
    _font_shorthand,
    _rules,
)
from textract_simulator.formats.pdf.layout import _leader_start, _segments
from textract_simulator.formats.pdf.reader import PdfWord

pytestmark = feature("Small text parsers")

LONG = 200_000


def quick(fn, *args):
    """fn(*args), which must come back fast: most patterns these parsers replaced took 1 to 5 s for a tenth of LONG."""
    start = time.perf_counter()
    result = fn(*args)
    assert time.perf_counter() - start < 5.0
    return result


# --- HTML: CSS ---------------------------------------------------------------------------------------------------

def test_declarations_lose_important_and_the_blanks_before_it(story):
    """CSS declarations are read without !important."""
    with story.then("names are in lower case, and values without !important"):
        assert _decls("color: red !important; Margin:0!important;;: x; font: 10pt  !important Arial !important") == {
            "color": "red", "margin": "0", "font": "10pt Arial"}
        assert _decls("a: \t!important b") == {"a": "b"}
        assert _decls("a: ! important") == {"a": "! important"}
    with story.then("a long input does not take long"):
        assert quick(_decls, "a:" + " " * LONG + "x") == {"a": "x"}


def print_media(css: str) -> str:
    return _cut_at_rules(css, _MEDIA, _OPEN, unwrap=True)


def other_at_rules(css: str) -> str:
    return _cut_at_rules(css, _AT_RULE, _OPEN_OR_END, unwrap=False)


@pytest.mark.parametrize("css, left", [
    ("@media print { a { x: 1 } }", " a { x: 1 } "),
    ("@media print{}b", "b"),
    ("@media x { a } @media only print and (x) { b } c", "@media x { a }  b  c"),
    ("@media printer { a{} b{} } c", " a{} b{}  c"),
    ("@media screen { @media print { a } }", "@media screen {  a  }"),
    ("@media print { a { b { c } } }", "@media print { a { b { c } } }"),       # blocks three deep: left alone
    ("@media x; print { a }", " a "),
    ("@media @media print { a }", " a "),
    ("@media print { a ", "@media print { a "),                                 # never closed
    ("@media print", "@media print"),
])
def test_print_media_rules_are_unwrapped(story, css, left):
    """Rules for print count, since a document is printed."""
    with story.then(f"{css!r} becomes {left!r}"):
        assert print_media(css) == left


@pytest.mark.parametrize("css, left", [
    ("@font-face { a } b", " b"),
    ("@keyframes k { from { a } to { b } } c", " c"),
    ("@import url(x); p { a }", "@import url(x); p { a }"),                     # ends at ";": no block
    ("@x ; @y { a } b", "@x ;  b"),
    ("@a@b{}c", "c"),
    ("@ { a } @X { b } @-x{c}d", "@ { a } @X { b } d"),                         # a name starts with a-z or "-"
    ("@a { b { c { d } } }", "@a { b { c { d } } }"),
    ("@a { b ", "@a { b "),
    ("@a", "@a"),
])
def test_other_at_rules_are_dropped(story, css, left):
    """Fonts, animations and the like do not disturb the rules around them."""
    with story.then(f"{css!r} becomes {left!r}"):
        assert other_at_rules(css) == left


def test_at_rules_in_long_style_sheets(story):
    """A long style sheet does not take long."""
    with story.then("print rules that never close are left alone, fast"):
        for css in ("@media print " * (LONG // 13), "@media print {" * (LONG // 14),
                    "@media print { " + "a { x: 1 } " * (LONG // 11)):
            assert quick(print_media, css) == css
    with story.then("so are other rules"):
        for css in ("@" + "a" * LONG, "@a;" * (LONG // 3), "@a {" * (LONG // 4)):
            assert quick(other_at_rules, css) == css
    with story.then("5000 closed ones are handled, fast"):
        assert quick(print_media, "@media print { a { x: 1 } } " * 5000) == " a { x: 1 }  " * 5000
        assert quick(other_at_rules, "@font-face { x: 1 } @supports (x) { a { x: 1 } } b" * 5000) == "  b" * 5000


def test_rules_of_a_style_sheet(story):
    """A style sheet gives rules in the order of their weight, and the page."""
    with story.when("a style sheet with media, page, font and animation rules is read"):
        rules, page = _rules("""@import url(x.css); p { color: red }
        @media screen { p { color: blue } }
        @media only print and (min-width: 1in) { td { padding: 1px } #t th { padding: 2px } }
        @page { size: 5in 7in; margin: 1in; @top-center { content: "x" } }
        @font-face { font-family: X } @keyframes spin { from { top: 0 } to { top: 1px } } h1 { margin: 0 }""")
    with story.then("the rules for print are there, the weakest first"):
        assert [(parts, decl) for _, _, parts, decl in rules] == [
            (["td"], {"padding": "1px"}), (["h1"], {"margin": "0"}), (["@import", "url(x.css);", "p"], {"color": "red"}),
            (["#t", "th"], {"padding": "2px"})]
    with story.then("the page size and margin are read"):
        assert page == {"@top": ("center", '"x"', {"content": '"x"'}), "size": "5in 7in", "margin": "1in"}


def test_selector_parts_are_cut_at_blanks_and_combinators(story):
    """Selectors are read with every way to combine them."""
    with story.when("selectors with >, ~, + and commas are read"):
        rules, _ = _rules("ul>li , table\t>  tbody ~tr+ td\n.x, a:hover, p::after, li:first-child{ x: 1 }")
    with story.then("each has its parts"):
        assert [parts for _, _, parts, _ in rules] == [["ul", "li"], ["li:first-child"],
                                                       ["table", "tbody", "tr", "td", ".x"]]
    with story.then("a long input does not take long"):
        assert [parts for _, _, parts, _ in quick(_rules, "a" + " " * LONG + "> b { x: 1 }")[0]] == [["a", "b"]]


@pytest.mark.parametrize("value, expected", [
    ("12px Arial", ("12px", "Arial")),
    ("italic bold 10.5pt/1.2 'Times New Roman', serif", ("10.5pt", "'Times New Roman', serif")),
    ("bold 1.5em/normal  Georgia", ("1.5em", "Georgia")),
    ("90% x", ("90%", "x")), ("2rem\n Verdana", ("2rem", "Verdana")),
    ("1px 2pt Courier", ("1px", "2pt Courier")),                    # the first length counts
    ("700 12px Arial", ("12px", "Arial")), ("x12px Arial", ("12px", "Arial")),
    ("12px Arial\n", ("12px", "Arial")), ("12px  ", ("12px", " ")), ("12px/ Arial", None),
    ("12px Arial,\n serif", None),                                   # a family on two lines is not read
    ("3px\nArial 4pt Helvetica", ("3px", "Arial 4pt Helvetica")), ("3px Arial\n4pt Helvetica", ("4pt", "Helvetica")),
    ("12px", None), ("12 Arial", None), ("12pxArial", None), ("Arial", None), ("", None), ("\n", None),
])
def test_font_shorthand(story, value, expected):
    """The font property gives size and family."""
    with story.then(f"{value!r} gives {expected}"):
        assert _font_shorthand(value) == expected


def test_font_shorthand_gives_size_and_family_unless_declared(story):
    """A font-family beside font wins; inherit takes the parent's."""
    story.given("a body with a font, a paragraph with its own family, and one that inherits")
    body = _El("body", {"style": "font: bold 12pt/1.2 Georgia, serif"})
    p = _El("p", {"style": "font: 20px Arial; font-family: Courier"}, body)
    plain = _El("p", {"style": "font: inherit"}, body)
    body.kids += [p, plain]
    with story.when("the styles are computed"):
        _compute(body, [], {})
    with story.then("the body has its font"):
        assert (body.style["font-size"], body.style["font-family"], body.style["_size"]) == ("12pt", "Georgia, serif", 16.0)
    with story.then("the first paragraph has its family"):
        assert (p.style["font-family"], p.style["_size"]) == ("Courier", 16.0)        # font-family declared: font not read
    with story.then("the second has the body's"):
        assert (plain.style["font-family"], plain.style["_size"]) == ("Georgia, serif", 16.0)


def test_font_shorthand_of_a_long_value(story):
    """A long value does not take long."""
    with story.then("three long values are read, fast"):
        assert quick(_font_shorthand, "1" * LONG + " x") is None
        assert quick(_font_shorthand, "1px " * (LONG // 4) + "\nx\ny") is None
        assert quick(_font_shorthand, "1" * LONG + "px x") == ("1" * LONG + "px", "x")


@pytest.mark.parametrize("size, points", [
    ("", (612, 792)), ("letter", (612, 792)), ("A4", (595.3, 841.9)), ("a4 landscape", (841.9, 595.3)),
    ("5in 7in", (360, 504)), ("7in 5in landscape", (504, 360)), ("5IN,7in", (360, 504)), ("100mm 20cm", (283.4, 567.0)),
    ("300pt 400px", (300, 300)), ("5in", (612, 792)), ("5in 6in 7in", (612, 792)), ("5 7", (612, 792)),
    ("x5.5in/-7inch", (396, 504)),
])
def test_page_size(story, size, points):
    """The size of @page is read in names and lengths."""
    pytest.importorskip("docx")
    section = quick(_Builder, _El("body"), {"size": size}).doc.sections[0]
    with story.then(f"it has {points} points"):
        assert (round(section.page_width.pt, 1), round(section.page_height.pt, 1)) == points


# --- PDF: dot leaders --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, start", [
    ("....", 0), ("Total....", 5), ("Total.....\n", 5), ("a·….·", 1), ("...", None), ("a...", None),
    ("....a", None), ("....\n\n", None), ("3.5.....", 3), ("", None), ("\n", None),
])
def test_leader_start(story, text, start):
    """Dots that lead to a page number are not part of a word."""
    with story.then(f"the dots of {text[:16]!r} start at {start}"):
        assert quick(_leader_start, text) == start


def test_a_leader_glued_to_a_word_is_cut_off_and_ends_the_line(story):
    """A row 'Widget A.......$12.00' has two parts."""
    story.given("the words of such a row")
    def word(text, x0, x1):
        return PdfWord(text, x0, x1, 100.0, 112.0, 110.0, 12.0, "Arial", False, False)
    segs = _segments([word("Widget", 10, 50), word("A.......", 53, 133), word("$12.00", 136, 170),
                      word(".....", 180, 200), word("end", 203, 220)])
    with story.then("the dots are cut off, and split the row"):
        assert [[w.text for w in s.words] for s in segs] == [["Widget", "A"], ["$12.00"], ["end"]]
    with story.then("the word ends where its text ends"):
        assert segs[0].words[1].x1 == 63.0 and [s.leader for s in segs] == [0.0, 133, 200]


# --- .docx: lengths ----------------------------------------------------------------------------------------------

def test_ooxml_and_css_lengths(story):
    """Lengths are read in every unit; anything else is 0."""
    with story.then("lengths of Word are read, also with a default"):
        assert [_tw(v) for v in (240, "240", " 12pt ", "1in", "2.54 cm", "-36", None, "", "abc", "1 2", "12 PT")] \
            == [12.0, 12.0, 12.0, 72.0, pytest.approx(72.0, abs=0.01), -1.8, 0.0, 0.0, 0.0, 0.0, 0.0]
        assert _tw("x", 5.0) == 5.0 and _tw(None, 7.0) == 7.0
    with story.then("lengths of CSS are read"):
        assert [_css_len(v) for v in ("12pt", " 1in ", "96 px", "50%", "7", None, "", "auto", "1pt 2pt")] \
            == [12.0, 72.0, 72.0, 50.0, 7.0, 0.0, 0.0, 0.0, 0.0]
    with story.then("a long input does not take long"):
        blanks = "1" + " " * LONG
        assert quick(_tw, blanks + "!") == 0.0 and quick(_css_len, blanks + "!") == 0.0
        assert quick(_tw, blanks + "pt ") == 1.0 and quick(_css_len, blanks + "pt ") == 1.0


# --- tables: the summary row -------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, summary", [
    ("Total", True), ("  TOTAL due", True), ("Subtotal", True), ("sub total", True), ("Sub-Total", True),
    ("sub - \ttotal:", True), ("Grand Total", True), ("Sum", True), ("sub--total", False), ("sub -", False),
    ("Totals", False), ("Summary", False), ("grand  total", False), ("The total", False), ("", False),
])
def test_summary_row_label(story, text, summary):
    """A row that starts with Total or Subtotal is a summary."""
    with story.then(f"{text[:16]!r} is {'a' if summary else 'no'} summary"):
        assert quick(_is_summary, text) is summary


def test_long_values_of_a_page_a_leader_and_a_label(story):
    """A value of 200,000 characters does not take long, wherever it stands."""
    with story.then("a page size that is one long number is not used"):
        pytest.importorskip("docx")
        section = quick(_Builder, _El("body"), {"size": "1" * LONG}).doc.sections[0]
        assert (round(section.page_width.pt, 1), round(section.page_height.pt, 1)) == (612, 792)
    with story.then("dots before a word are no leader, and dots after it are"):
        assert quick(_leader_start, "." * LONG + "x") is None
        assert quick(_leader_start, "x" + "." * LONG) == 1
    with story.then("a label is read through its blanks"):
        assert quick(_is_summary, "sub" + " " * LONG + "x") is False
        assert quick(_is_summary, "sub" + " " * LONG + "- total") is True
