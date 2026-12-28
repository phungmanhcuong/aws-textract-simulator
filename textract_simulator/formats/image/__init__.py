"""Pictures of pages (PNG, JPEG, TIFF, and PDF pages without a text layer), read with a free OCR engine on this computer:
the `[ocr]` extra (RapidOCR, OpenCV). The picture is cleaned and straightened, read, and its rulings, shading and
checkboxes are found; the PDF simulator's layout rules do the rest."""
from __future__ import annotations

import copy
import hashlib
import io
from typing import Callable, Optional

NAME = "image"
EXTENSIONS = (".png", ".jpg", ".jpeg", ".tif", ".tiff")
INSTALL = "install the [ocr] extra (pip install 'aws-textract-simulator[ocr]') to read pictures on this computer, or pass ocr_images"


_READ: dict = {}        # the last pictures read


def sniff(data: bytes) -> bool:
    return data[:4] in (b"\x89PNG", b"II*\x00", b"MM\x00*") or data[:3] == b"\xff\xd8\xff"


def available() -> bool:
    """The OCR engine is installed."""
    from importlib.util import find_spec
    return all(find_spec(m) is not None for m in ("rapidocr", "onnxruntime", "cv2"))


def scan_page(picture, dpi: float, idx: int) -> tuple:
    """(PdfPage, place) for a Pillow picture; place(blocks) moves blocks from the straightened page to the picture."""
    import numpy as np

    from .place import to_picture
    from .read import read_picture
    grey = np.asarray(picture.convert("L"))
    key = (hashlib.sha256(grey.tobytes()).digest(), grey.shape, round(dpi, 1))
    if key not in _READ:                    # one document is often read twice: for the answer, and to look things up
        while len(_READ) >= 6:
            _READ.pop(next(iter(_READ)))
        _READ[key] = read_picture(grey, dpi, idx)
    page, clean = copy.deepcopy(_READ[key][0]), _READ[key][1]
    page.idx = idx
    return page, (lambda blocks: to_picture(blocks, clean)) if clean.turned else None


def frames(data: bytes) -> list:
    """The pages of a picture file as (picture, dots per inch): a TIFF may have several. A picture says little about
    its real size, so a page is taken to be 8.5 inches (its shorter side), unless the file's own figure gives a
    size a page can have."""
    from PIL import Image, ImageOps, ImageSequence
    out = []
    with Image.open(io.BytesIO(data)) as im:
        for frame in ImageSequence.Iterator(im):
            pic = ImageOps.exif_transpose(frame).convert("RGB")
            short = min(pic.size)
            told = float((frame.info.get("dpi") or (0, 0))[0] or 0)
            # (a strip or a stamp is no page: at least 72 dots per inch)
            out.append((pic, told if told and 5.0 <= short / told <= 14.0 else max(short / 8.5, max(pic.size) / 17.0, 72.0)))
    return out


def simulate(data: bytes, feats: set, response: str, confidence: float,
             ocr_images: Optional[Callable[[bytes], dict]] = None) -> dict:
    """Textract-shaped response for a picture."""
    from ...registry import UnsupportedFormatError
    if ocr_images is not None:
        return ocr_images(data)
    if not available():
        raise UnsupportedFormatError(f"this is a PNG/JPEG/TIFF image: {INSTALL}, or send it to Textract")
    from ...core.emit import _emit
    from ..pdf.layout import _PdfLayout
    try:
        pictures = frames(data)
    except Exception as e:  # noqa: BLE001  (Pillow raises many kinds)
        raise UnsupportedFormatError(f"this picture is damaged: {e}") from None
    pages, places = [], []
    for i, (picture, dpi) in enumerate(pictures):
        page, place = scan_page(picture, dpi, i)
        pages.append(page)
        places.append(place)
    seed = hashlib.sha256(data + ",".join(sorted(feats)).encode() + response.encode()).digest()
    return placed(_emit(_PdfLayout(pages).run(), feats, response, float(confidence), seed), places)


def placed(response: dict, places: list) -> dict:
    """The response with the blocks of every turned page moved to where they are on its picture."""
    page, blocks = -1, []
    for b in response["Blocks"] + [{"BlockType": "PAGE"}]:
        if b["BlockType"] == "PAGE":
            if blocks and page < len(places) and places[page] is not None:
                places[page](blocks)
            page, blocks = page + 1, []
        blocks.append(b)
    return response
