"""
Layer 1 of extraction: get raw text (and images) out of a PDF file.

Strategy:
  1. Try pdfplumber first (fast, works for text-based/"digital" PDFs).
  2. If a page yields almost no text (below OCR_TEXT_THRESHOLD_CHARS),
     assume it's a scanned image and fall back to OCR (pytesseract) on
     a rendered image of that page (via PyMuPDF/fitz for rasterizing).
  3. Images embedded in the PDF (product photos/diagrams) are extracted
     separately via PyMuPDF regardless of the text path taken.
"""

import io
import pdfplumber
import fitz  # PyMuPDF
import pytesseract
from PIL import Image

from app.config import settings


class ExtractionResult:
    def __init__(self):
        self.raw_text: str = ""
        self.used_ocr: bool = False
        self.page_texts: list[str] = []
        self.images: list[bytes] = []  # raw image bytes, in page order


def extract_text_and_images(pdf_bytes: bytes) -> ExtractionResult:
    result = ExtractionResult()

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if len(text.strip()) < settings.OCR_TEXT_THRESHOLD_CHARS:
                # Likely a scanned/image-only page -> OCR fallback
                ocr_text = _ocr_page(pdf_bytes, page.page_number - 1)
                if len(ocr_text.strip()) > len(text.strip()):
                    text = ocr_text
                    result.used_ocr = True
            result.page_texts.append(text)

    result.raw_text = "\n".join(result.page_texts)

    # Extract embedded images with PyMuPDF (used for the "Images" section
    # of the PDF — product photos, diagrams — not for OCR itself)
    result.images = _extract_embedded_images(pdf_bytes)

    return result


def _ocr_page(pdf_bytes: bytes, page_index: int) -> str:
    """Rasterize a single page to an image and run Tesseract OCR on it."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc.load_page(page_index)
    # 300 DPI-ish rendering for decent OCR accuracy
    pix = page.get_pixmap(matrix=fitz.Matrix(3, 3))
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    doc.close()
    return pytesseract.image_to_string(img)


def _extract_embedded_images(pdf_bytes: bytes) -> list[bytes]:
    images = []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    for page_index in range(len(doc)):
        page = doc.load_page(page_index)
        for img in page.get_images(full=True):
            xref = img[0]
            base_image = doc.extract_image(xref)
            images.append(base_image["image"])
    doc.close()
    return images
