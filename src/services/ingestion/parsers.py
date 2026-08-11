import io
from dataclasses import dataclass
from typing import Callable, Awaitable

import structlog
from bs4 import BeautifulSoup
from pypdf import PdfReader

logger = structlog.get_logger(__name__)


@dataclass
class ParsedDocument:
    text: str
    metadata: dict
    pages: list[str] | None = None
    sections: list[dict] | None = None


ParserFunc = Callable[[bytes, str], Awaitable[ParsedDocument]]


class ParserRegistry:
    def __init__(self):
        self._parsers: dict[str, ParserFunc] = {}

    def register(self, extension: str, parser_func: ParserFunc):
        self._parsers[extension] = parser_func

    def get(self, extension: str) -> ParserFunc | None:
        return self._parsers.get(extension)


class DocumentParser:
    def __init__(self):
        self._registry = ParserRegistry()
        self._register_defaults()

    def _register_defaults(self):
        self._registry.register(".pdf", self._parse_pdf)
        self._registry.register(".docx", self._parse_docx)
        self._registry.register(".txt", self._parse_text)
        self._registry.register(".md", self._parse_text)
        self._registry.register(".markdown", self._parse_text)
        self._registry.register(".csv", self._parse_text)
        self._registry.register(".json", self._parse_text)
        self._registry.register(".html", self._parse_html)
        self._registry.register(".htm", self._parse_html)
        self._registry.register(".xlsx", self._parse_xlsx)

    async def parse(self, content: bytes, content_type: str, filename: str) -> ParsedDocument:
        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        parser_func = self._registry.get(ext)

        if parser_func is None:
            raise ValueError(f"Unsupported file type: {ext} ({filename})")

        return await parser_func(content, filename)

    async def _parse_pdf(self, content: bytes, filename: str) -> ParsedDocument:
        reader = PdfReader(io.BytesIO(content))
        pages = []
        for page in reader.pages:
            text = page.extract_text() or ""
            pages.append(text)

        return ParsedDocument(
            text="\n\n".join(pages),
            metadata={
                "page_count": len(reader.pages),
                "filename": filename,
            },
            pages=pages,
        )

    async def _parse_docx(self, content: bytes, filename: str) -> ParsedDocument:
        from docx import Document

        doc = Document(io.BytesIO(content))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]

        sections = []
        current_section = {"heading": "Introduction", "content": []}

        for p in doc.paragraphs:
            if p.style and p.style.name.startswith("Heading"):
                if current_section["content"]:
                    sections.append(current_section)
                current_section = {"heading": p.text, "content": []}
            else:
                current_section["content"].append(p.text)

        if current_section["content"]:
            sections.append(current_section)

        return ParsedDocument(
            text="\n\n".join(paragraphs),
            metadata={
                "paragraph_count": len(paragraphs),
                "section_count": len(sections),
                "filename": filename,
            },
            sections=[{"heading": s["heading"], "text": "\n".join(s["content"])} for s in sections],
        )

    async def _parse_text(self, content: bytes, filename: str) -> ParsedDocument:
        text = content.decode("utf-8", errors="replace")
        return ParsedDocument(
            text=text,
            metadata={
                "char_count": len(text),
                "line_count": text.count("\n") + 1,
                "filename": filename,
            },
        )

    async def _parse_html(self, content: bytes, filename: str) -> ParsedDocument:
        soup = BeautifulSoup(content, "lxml")
        for script in soup(["script", "style"]):
            script.decompose()
        text = soup.get_text(separator="\n", strip=True)
        title = soup.title.string if soup.title else None

        return ParsedDocument(
            text=text,
            metadata={
                "title": title,
                "filename": filename,
            },
        )

    async def _parse_xlsx(self, content: bytes, filename: str) -> ParsedDocument:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        all_text = []

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            all_text.append(f"## Sheet: {sheet_name}")
            for row in ws.iter_rows(values_only=True):
                row_text = "\t".join(str(cell) if cell is not None else "" for cell in row)
                if row_text.strip():
                    all_text.append(row_text)

        return ParsedDocument(
            text="\n".join(all_text),
            metadata={
                "sheet_count": len(wb.sheetnames),
                "sheets": wb.sheetnames,
                "filename": filename,
            },
        )


parser = DocumentParser()
