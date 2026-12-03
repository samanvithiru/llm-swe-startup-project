"""Real PDF documents covering import limits, unsupported layouts and bad axes."""
import pymupdf
import pytest

from app.pdf_import import MAX_PDF_BYTES, PDFImportError, import_sway_pdf
from test_pdf_import import sway_pdf
from test_pdf_grid_contract import gridded_sway_pdf


def replace_header(page, text):
    page.add_redact_annot(pymupdf.Rect(0, 65, 800, 88))
    page.apply_redactions()
    page.insert_text((30, 80), text, fontsize=9)


def test_direct_import_size_limit():
    with pytest.raises(PDFImportError, match="10 MB"):
        import_sway_pdf(b'%PDF-' + b' ' * MAX_PDF_BYTES)


def test_password_protected_and_overlong_documents():
    with pymupdf.open(stream=sway_pdf(), filetype='pdf') as doc:
        encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw='owner', user_pw='reader')
    with pytest.raises(PDFImportError, match="Password-protected"):
        import_sway_pdf(encrypted)
    with pymupdf.open() as doc:
        for _ in range(81):
            doc.new_page()
        content = doc.tobytes()
    with pytest.raises(PDFImportError, match="between 1 and 80"):
        import_sway_pdf(content)


def test_invalid_dimensions_and_inconsistent_stages():
    for header, message in [
        ("0' x 28' stage | 2 performers", "invalid stage dimensions"),
        ("76' x 56' stage | 2 performers", "dimensions differ"),
    ]:
        with pymupdf.open(stream=sway_pdf(), filetype='pdf') as doc:
            replace_header(doc[1], header)
            content = doc.tobytes()
        with pytest.raises(PDFImportError, match=message):
            import_sway_pdf(content)


def test_stage_border_is_required():
    with pymupdf.open() as doc:
        page = doc.new_page(width=800, height=600)
        page.insert_text((30, 55), 'F1')
        page.insert_text((30, 80), "38' x 28' stage | 2 performers")
        content = doc.tobytes()
    with pytest.raises(PDFImportError, match="stage boundary"):
        import_sway_pdf(content)


def test_excessive_vector_drawing_complexity_is_rejected():
    with pymupdf.open(stream=sway_pdf(), filetype='pdf') as doc:
        shape = doc[0].new_shape()
        for i in range(30001):
            shape.draw_line((i % 100, 100), (i % 100, 101))
            shape.finish(color=(0, 0, 0))
        shape.commit()
        content = doc.tobytes()
    with pytest.raises(PDFImportError, match="complexity exceeds"):
        import_sway_pdf(content)


def test_duplicate_dancer_names_are_rejected():
    with pymupdf.open(stream=sway_pdf(), filetype='pdf') as doc:
        page = doc[0]
        box = page.search_for('Beta')[0]
        page.add_redact_annot(box)
        page.apply_redactions()
        size = 7
        page.insert_text((470 - pymupdf.get_text_length('Alpha', fontsize=size) / 2, 318), 'Alpha', fontsize=size)
        content = doc.tobytes()
    with pytest.raises(PDFImportError, match="duplicate dancer label"):
        import_sway_pdf(content)


@pytest.mark.parametrize('labels', [
    [None, 1, 2, 3, 4, 5, 6, 7, None],
    [0, 1, 2, 3, 4, 5, 6, 7, 6],
    [0, 1, 2, 3, 4, 6, 5, 7, 8],
    [0, 1, 2, 3.5, 4, 5, 6, 7, 8],
])
def test_incomplete_or_distorted_axes_do_not_become_false_grid_metadata(labels):
    with pymupdf.open(stream=gridded_sway_pdf(4), filetype='pdf') as doc:
        page = doc[0]
        page.add_redact_annot(pymupdf.Rect(180, 452, 590, 480))
        page.apply_redactions()
        for index, label in enumerate(labels):
            if label is None:
                continue
            text = str(label)
            x = 200 + 380 * index / 8
            page.insert_text((x - pymupdf.get_text_length(text, fontsize=7) / 2, 465), text, fontsize=7)
        content = doc.tobytes()
    result = import_sway_pdf(content)
    assert 'grid' not in result['routine']['stage']
    assert len(result['routine']['formations'][0]['dancers']) == 2
