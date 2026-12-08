from io import BytesIO
from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.models.resume import ResumeFileType

MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARACTERS = 150_000


class ResumeTextError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _validate_length(text: str) -> str:
    if len(text) > MAX_EXTRACTED_CHARACTERS:
        raise ResumeTextError("text_limit_exceeded")
    return text


def _extract_pdf(content: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ResumeTextError("encrypted_pdf")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ResumeTextError("page_limit_exceeded")
        parts = [page.extract_text() or "" for page in reader.pages]
    except ResumeTextError:
        raise
    except (PdfReadError, ValueError, OSError, EOFError, NotImplementedError) as exc:
        raise ResumeTextError("malformed_pdf") from exc
    return _validate_length("\n".join(parts))


def _extract_docx(content: bytes) -> str:
    try:
        document = Document(BytesIO(content))
        parts = [paragraph.text for paragraph in document.paragraphs]
        parts.extend(
            cell.text
            for table in document.tables
            for row in table.rows
            for cell in row.cells
        )
    except (
        AttributeError,
        BadZipFile,
        PackageNotFoundError,
        ValueError,
        OSError,
        XMLSyntaxError,
    ) as exc:
        raise ResumeTextError("malformed_docx") from exc
    return _validate_length("\n".join(parts))


def extract_resume_text(file_type: ResumeFileType, content: bytes) -> str:
    if file_type == ResumeFileType.PDF:
        return _extract_pdf(content)
    if file_type == ResumeFileType.DOCX:
        return _extract_docx(content)
    raise ResumeTextError("unsupported_file_type")
