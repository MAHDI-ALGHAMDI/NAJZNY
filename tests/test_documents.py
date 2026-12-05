import docx
import pytest
from pypdf import PdfWriter

from najizni.documents import DocumentError, load_document

ARABIC = "الذكاء الاصطناعي يغير طريقة التعلم"


def minimal_pdf(pages: list[str]) -> bytes:
    """A tiny valid PDF with one line of Latin text per page."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>")
    font_id = 3 + 2 * len(pages)
    for i, text in enumerate(pages):
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {4 + 2 * i} 0 R >>"
        )
        objs.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = b"%PDF-1.4\n"
    offsets = []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def test_txt_utf8_arabic(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text(ARABIC, encoding="utf-8")
    assert load_document(p).text == ARABIC


def test_txt_windows_arabic_encoding(tmp_path):
    p = tmp_path / "old.txt"
    p.write_bytes(ARABIC.encode("cp1256"))
    assert load_document(p).text == ARABIC


def test_arabic_presentation_forms_are_normalized(tmp_path):
    p = tmp_path / "forms.txt"
    p.write_text("ﻭﺎﺣﺪ", encoding="utf-8")  # "واحد" as presentation forms
    assert load_document(p).text == "واحد"


def test_docx(tmp_path):
    d = docx.Document()
    d.add_paragraph("Lecture 1")
    d.add_paragraph(ARABIC)
    p = tmp_path / "notes.docx"
    d.save(p)
    assert load_document(p).text == f"Lecture 1\n{ARABIC}"


def test_pdf_pages(tmp_path):
    p = tmp_path / "slides.pdf"
    p.write_bytes(minimal_pdf(["First page", "Second page"]))
    doc = load_document(p)
    assert doc.pages == ["First page", "Second page"]


def test_scanned_pdf_gets_a_helpful_error(tmp_path):
    w = PdfWriter()
    w.add_blank_page(width=612, height=792)
    p = tmp_path / "scan.pdf"
    with open(p, "wb") as f:
        w.write(f)
    with pytest.raises(DocumentError, match="scanned"):
        load_document(p)


def test_broken_file(tmp_path):
    p = tmp_path / "broken.docx"
    p.write_text("not a zip")
    with pytest.raises(DocumentError, match="Cannot read"):
        load_document(p)
