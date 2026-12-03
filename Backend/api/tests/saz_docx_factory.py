"""
Побудова синтетичних файлів Word (.docx) з розкладом для тестів імпорту САЗ.

Справжні файли розкладу факультетів містять імена викладачів, тож у репозиторій їх не кладемо: тести самі
збирають мінімальний .docx (лише word/document.xml - саме його читає api.services.saz_docx) з тими самими
особливостями розмітки - об'єднання клітинок по горизонталі (gridSpan) і вертикалі (vMerge), табуляції й
абзаци всередині клітинки.

Примітка щодо використання ШІ: модуль згенеровано ШІ (Claude) за структурою реальних файлів розкладу.
"""

import io
import zipfile
from html import escape

NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def cell(text="", span=1, merge=None):
    """Клітинка: text може містити «\\n» (новий абзац) і «\\t» (табуляція); merge - "restart" або "continue"."""
    properties = ""
    if span > 1:
        properties += f'<w:gridSpan w:val="{span}"/>'
    if merge == "restart":
        properties += '<w:vMerge w:val="restart"/>'
    elif merge == "continue":
        properties += "<w:vMerge/>"
    paragraphs = "".join(_paragraph(line) for line in text.split("\n")) or "<w:p/>"
    return f"<w:tc><w:tcPr>{properties}</w:tcPr>{paragraphs}</w:tc>"


def _paragraph(line):
    runs = "<w:r><w:tab/></w:r>".join(
        f'<w:r><w:t xml:space="preserve">{escape(part, quote=False)}</w:t></w:r>' for part in line.split("\t")
    )
    return f"<w:p>{runs}</w:p>"


def document_xml(paragraphs, rows, extra_tables=()):
    """Тіло документа: абзаци перед таблицею, потім таблиці (спершу extra_tables, у кінці - розклад)."""
    body = "".join(_paragraph(text) for text in paragraphs)
    for table_rows in (*extra_tables, rows):
        body += "<w:tbl>" + "".join("<w:tr>" + "".join(row) + "</w:tr>" for row in table_rows) + "</w:tbl>"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{NAMESPACE}"><w:body>{body}</w:body></w:document>'
    )


def make_docx(paragraphs, rows, extra_tables=(), xml=None):
    """Байти .docx: zip-архів із word/document.xml (готовий xml можна передати напряму)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        content = xml if xml is not None else document_xml(paragraphs, rows, extra_tables)
        archive.writestr("word/document.xml", content)
    return buffer.getvalue()


def economics_like_docx():
    """
    Як у файлі ФЕН: «Група» й «Ауд.» у заголовку займають по 3 колонки, а в рядках клітинки мають іншу ширину;
    прізвище перед ініціалами; спеціальності немає - лише освітня програма і «БП-1».
    """
    header = [
        cell("День"),
        cell("Час"),
        cell("Дисципліна, викладач", span=2),
        cell("Група", span=3),
        cell("Тиждень"),
        cell("Ауд.", span=3),
        cell(""),
    ]
    rows = [
        header,
        [
            cell("Понеділок"),
            cell("8.30-9.50"),
            cell("Англійська мова ст. викл. Тестенко І.Д.", span=2),
            cell("13", span=3),
            cell("2-14"),
            cell("3-406", span=3),
        ],
        [
            cell("Понеділок"),
            cell("13.30-14.50"),
            cell("Англійська мова Вакансія", span=2),
            cell("29", span=3),
            cell("2-14"),
            cell("", span=3),
        ],
        [
            cell("Вівторок"),
            cell("8.30-9.50"),
            cell("Політична економія\nст.викл. Пробенко Т.П", span=3),
            cell("всі"),
            cell("2", span=3),
            cell("1-220", span=3),
        ],
        [
            cell("Вівторок"),
            cell("10.00-11.20"),
            cell("Основи підприємн. діяльності\nдоц. Зразко О.О..", span=3),
            cell("1ек"),
            cell("4,6-14", span=3),
            cell("6-201", span=3),
        ],
        [
            cell("Вівторок"),
            cell("11.40-13.00"),
            cell("Вступна лекція\nТест Тестович", span=3),
            cell("лекція"),
            cell("1", span=3),
            cell("КМЦ-3", span=3),
        ],
    ]
    paragraphs = ["Факультет тестових наук", "Освітня програма ТЕСТ1, ТЕСТ2 рівень вищої освіти та рік навчання БП-1"]
    return make_docx(paragraphs, rows)
