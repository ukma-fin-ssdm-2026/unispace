"""
Читання таблиць розкладу з файлу Word (.docx) для імпорту САЗ (FR-004).

Частина факультетів НаУКМА публікує розклад не як сторінку попереднього перегляду САЗ, а як файл Word.
Таблиця в ньому має ті самі колонки («День | Час | Дисципліна, викладач | Група | Тижні | Аудиторія»),
тож модуль лише перетворює .docx на ту саму прямокутну сітку тексту, яку для HTML будує saz_parser,
а розбір рядків розкладу лишається спільним.

.docx - це zip-архів, а таблиці лежать у word/document.xml. Модуль використовує лише стандартну бібліотеку
(zipfile, xml.etree), щоб не додавати залежностей, і захищається від шкідливих файлів:
- розмір розпакованого document.xml обмежено (захист від «zip-бомби»);
- XML з оголошенням DOCTYPE відхиляється, тож атаки через розкриття сутностей (billion laughs) неможливі;
- кількість рядків, колонок і об'єднання клітинок обмежено, як і для HTML (REL-H04).

Примітка щодо використання ШІ: модуль згенеровано ШІ (Claude) за реальними файлами розкладу факультетів;
поведінку перевіряють тести test_saz_docx.py на синтетичних анонімізованих .docx.
"""

import io
import zipfile
from dataclasses import dataclass

# Bandit B405: XML читається лише після перевірки розміру й відсутності DOCTYPE/ENTITY (див. _load_document).
from xml.etree import ElementTree  # nosec B405

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOCUMENT_XML = "word/document.xml"

MAX_DOCUMENT_XML_BYTES = 20 * 1024 * 1024
MAX_TABLE_ROWS = 2000
MAX_TABLE_COLUMNS = 50


class DocxReadError(ValueError):
    """Файл не вдалося прочитати як документ Word з розкладом."""


@dataclass(frozen=True)
class Cell:
    """Клітинка рядка таблиці Word: текст і колонки сітки, які вона займає (gridSpan)."""

    text: str
    start: int
    span: int


def read_tables(data):
    """
    Повертає список (текст_перед_таблицею, рядки) для кожної таблиці документа в порядку появи.
    Рядок - список Cell у тому порядку, у якому клітинки записані в Word. Ширина клітинок (gridSpan) у різних
    рядках однієї таблиці буває різною, тож парсер зіставляє їх із заголовком за порядком, а колонки сітки
    (start, span) потрібні як запасний варіант. Клітинка, об'єднана по вертикалі, повторює текст верхньої.
    Абзаци й табуляції всередині клітинки зберігаються як «\\n» - за ними розділяють дисципліну й викладача.
    """
    body = _load_document(data).find(f"{W}body")
    if body is None:
        raise DocxReadError("У файлі Word немає вмісту документа")

    tables, paragraphs = [], []
    for element in body:
        if element.tag == f"{W}p":
            text = _paragraph_text(element).strip()
            if text:
                paragraphs.append(text)
        elif element.tag == f"{W}tbl":
            tables.append((" ".join(paragraphs), _table_rows(element)))
    return tables


def _load_document(data):
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise DocxReadError("Файл пошкоджено: це не документ Word (.docx)") from error
    with archive:
        try:
            info = archive.getinfo(DOCUMENT_XML)
        except KeyError as error:
            raise DocxReadError("Це zip-архів, але не документ Word (.docx)") from error
        if info.file_size > MAX_DOCUMENT_XML_BYTES:
            raise DocxReadError("Документ Word завеликий для розкладу")
        with archive.open(info) as stream:
            xml = stream.read(MAX_DOCUMENT_XML_BYTES + 1)
    if len(xml) > MAX_DOCUMENT_XML_BYTES:
        raise DocxReadError("Документ Word завеликий для розкладу")
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise DocxReadError("Документ Word містить недозволені оголошення DOCTYPE/ENTITY")
    try:
        # Bandit B314: DOCTYPE і сутності відхилено вище, розмір обмежено - атаки через XML неможливі.
        return ElementTree.fromstring(xml)  # nosec B314
    except ElementTree.ParseError as error:
        raise DocxReadError("Документ Word пошкоджено: не вдалося прочитати його вміст") from error


def _paragraph_text(paragraph):
    parts = []
    for node in paragraph.iter():
        if node.tag == f"{W}t" and node.text:
            parts.append(node.text)
        elif node.tag in (f"{W}tab", f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts)


def _cell_text(cell):
    lines = (_paragraph_text(paragraph) for paragraph in cell.findall(f"{W}p"))
    return "\n".join(line for line in lines if line.strip())


def _int_attr(element, name, default=1):
    if element is None:
        return default
    value = element.get(f"{W}{name}", "")
    return int(value) if value.isdigit() else default


def _table_rows(table):
    rows = table.findall(f"{W}tr")
    if len(rows) > MAX_TABLE_ROWS:
        raise DocxReadError(f"Таблиця розкладу має понад {MAX_TABLE_ROWS} рядків")

    result, merged_above = [], {}
    for row in rows:
        cells, column = [], 0
        for cell in row.findall(f"{W}tc"):
            properties = cell.find(f"{W}tcPr")
            span = _int_attr(properties.find(f"{W}gridSpan") if properties is not None else None, "val")
            if not 1 <= span <= MAX_TABLE_COLUMNS or column + span > MAX_TABLE_COLUMNS:
                raise DocxReadError(f"Таблиця розкладу має некоректне об'єднання або понад {MAX_TABLE_COLUMNS} колонок")
            v_merge = properties.find(f"{W}vMerge") if properties is not None else None
            if v_merge is not None and v_merge.get(f"{W}val") != "restart":
                text = merged_above.get(column, "")  # продовження клітинки, об'єднаної по вертикалі
            else:
                text = _cell_text(cell)
            if v_merge is not None:
                merged_above[column] = text
            else:
                merged_above.pop(column, None)
            cells.append(Cell(text=text, start=column, span=span))
            column += span
        result.append(cells)
    return result
