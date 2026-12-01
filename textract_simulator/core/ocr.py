"""How Textract reads printed text, as seen in its real output on Word-made PDFs.

Every format simulator that lays out text passes each printed word through `reading_kind` so the simulated WORD
blocks read the way Textract reads the rendered page.
"""
from __future__ import annotations

# real Textract output reads dashes as "-" (40 of 40) and curly quotes as straight ones (31 of 31)
_DASHES = str.maketrans({"—": "-", "–": "-", "‒": "-", "―": "-", "−": "-", "“": '"', "”": '"', "„": '"',
                         "‟": '"', "‘": "'", "’": "'", "‚": "'", "‛": "'"})

SEPARATORS = ("|", "¦", "‖")


def reading_kind(text: str) -> tuple:
    """(kind, text) for one printed word: kind "w" is a WORD, "sep" is a column separator that is not a WORD and
    splits the LINE (a lone "|": 8 of 8), "blank" takes space but is not a WORD (runs of underscores: 8 of 8)."""
    if text in SEPARATORS:
        return "sep", text
    if set(text) <= {"_"}:
        return "blank", text
    return "w", text.translate(_DASHES)
