"""
Тести імпорту розкладу з файлів Word (.docx) факультетів (FR-004) і захисту від шкідливих файлів (REL-002).

Файли будуються в пам'яті (api/tests/saz_docx_factory.py) з тими самими особливостями, що в реальних
розкладах факультетів: порожня клітинка замість «День», «Тиждень» і «Ауд.» замість «Тижні» й «Аудиторія»,
різна ширина клітинок у рядках однієї таблиці, викладач після табуляції чи нового абзацу, з посадою і
прізвищем перед ініціалами. Реальні файли з іменами викладачів у репозиторій не потрапляють.

Примітка щодо використання ШІ: тести згенеровано ШІ (Claude) за реальними файлами розкладу факультетів;
переглянуто й запущено авторкою PR (Ольга Михайлик).
"""

import io
import zipfile
from datetime import time
from pathlib import Path
from time import perf_counter

import pytest

from api.services import saz_docx
from api.services.saz_parser import (
    LECTURE,
    SazParseError,
    parse_room,
    parse_schedule_file,
    split_subject_and_teacher,
)
from api.tests.saz_docx_factory import cell, economics_like_docx, make_docx

pytestmark = pytest.mark.req("FR-004")

HTML_FIXTURE = Path(__file__).parent.parent / "fixtures" / "saz" / "schedule_preview.html"


def history_like_docx():
    """Як у файлі ФГН: заголовок без «День», дні об'єднано по вертикалі, табуляція перед викладачем."""
    header = [cell(""), cell("Час"), cell("Дисципліна, викладач"), cell("Група"), cell("Тижні"), cell("Аудиторія")]
    rows = [
        header,
        [
            cell("Понеділок", merge="restart"),
            cell("10.00-11.20"),
            cell("Англійська мова\tдоц. Я. Тестова"),
            cell("А1"),
            cell("2-14"),
            cell("9-17а"),
        ],
        [
            cell(merge="continue"),
            cell("11.40-13.00"),
            cell("Історія України\nст. викл. М. Пробний"),
            cell("лекція / "),
            cell("5 / "),
            cell("дистанційно"),
        ],
        [
            cell("П `ятниця"),
            cell("8:30-9:50"),
            cell("Історична географія\nст. викл. Я. Зразкова"),
            cell("1"),
            cell("2, 9, 10"),
            cell("3-403б"),
        ],
        [cell("П `ятниця"), cell("10:00-11:20"), cell(""), cell(""), cell(""), cell("")],
    ]
    military = [[cell("ДАТА"), cell("Пара"), cell("Всі потоки")], [cell("01.10.2026"), cell("15.00"), cell("Лекція")]]
    paragraphs = [
        "Факультет тестових наук",
        "Розклад занять на осінній семестр",
        "спеціальність «Тестова історія» 1 р. н.",
    ]
    return make_docx(paragraphs, rows, extra_tables=[military])


# --- Розбір файлів Word ---


def test_history_like_docx_is_parsed():
    # Act
    schedule = parse_schedule_file(history_like_docx())

    # Assert
    assert (schedule.specialty, schedule.year) == ("Тестова історія", 1)
    assert len(schedule.entries) == 3  # порожній слот у п'ятницю пропущено, таблицю військової підготовки - теж
    english, history, geography = schedule.entries
    assert (english.weekday, english.start, english.end) == (0, time(10), time(11, 20))
    assert (english.subject, english.teacher, english.group) == ("Англійська мова", "Я. Тестова", "а1")
    assert english.room == ("9", "17а")
    assert history.weekday == 0  # клітинку «Понеділок» об'єднано по вертикалі
    assert (history.teacher, history.group, history.weeks) == ("М. Пробний", LECTURE, (5,))
    assert history.online_only and history.room is None
    assert (geography.weekday, geography.weeks, geography.room) == (4, (2, 9, 10), ("3", "403б"))


def test_economics_like_docx_with_different_cell_widths_is_parsed():
    # Act
    schedule = parse_schedule_file(economics_like_docx())

    # Assert
    assert (schedule.specialty, schedule.year) == ("ТЕСТ1, ТЕСТ2", 1)
    assert schedule.warnings == []
    rows = [(e.weekday, e.subject, e.teacher, e.group, e.weeks[0], e.room_raw) for e in schedule.entries]
    assert rows == [
        (0, "Англійська мова", "І.Д. Тестенко", "13", 2, "3-406"),
        (0, "Англійська мова", "", "29", 2, ""),
        (1, "Політична економія", "Т.П. Пробенко", LECTURE, 2, "1-220"),
        (1, "Основи підприємн. діяльності", "О.О. Зразко", "1 ек", 4, "6-201"),
        (1, "Вступна лекція", "Тест Тестович", LECTURE, 1, "КМЦ-3"),
    ]


def test_html_page_is_still_recognized_from_bytes():
    # Act: HTML-сторінка САЗ приходить як байти, тип визначається за вмістом
    schedule = parse_schedule_file(HTML_FIXTURE.read_bytes() + b"\xff")

    # Assert
    assert schedule.specialty == "Тестова інженерія"
    assert schedule.entries


@pytest.mark.parametrize(
    "cell_text,expected",
    [
        ("Англійська мова\tст. викл. І. Сем'янків", ("Англійська мова", "І. Сем'янків")),
        ("Англійська мова ст. викл. Піроженко І.Д.", ("Англійська мова", "І.Д. Піроженко")),
        ("Регіональна економіка \nдоц. Мірошниченко В.В.", ("Регіональна економіка", "В.В. Мірошниченко")),
        ("УМ за фахом \n(марк.) доц. Куцак Г.М..", ("УМ за фахом (марк.)", "Г.М. Куцак")),
        ("Вища математика ст.викл. Захарійченко Ю.О", ("Вища математика", "Ю.О. Захарійченко")),
        ("Інавгураційна лекція \nпроф. Максим Буткевич", ("Інавгураційна лекція", "Максим Буткевич")),
        ("Англійська мова Вакансія", ("Англійська мова", "")),
        ("Кредити, вибіркові, САЗ: як жити?", ("Кредити, вибіркові, САЗ: як жити?", "")),
    ],
)
def test_subject_and_teacher_formats_from_faculty_files(cell_text, expected):
    assert split_subject_and_teacher(cell_text) == expected


@pytest.mark.req("REL-002")
def test_long_run_of_dots_in_cell_is_handled_in_linear_time():
    # Arrange: клітинка з 50 000 крапок усередині тексту (шкідливий або зіпсований файл)
    text = "Дисципліна" + "." * 50_000 + " доц. Г.М. Куцак.."

    # Act
    started = perf_counter()
    subject, teacher = split_subject_and_teacher(text)
    elapsed = perf_counter() - started

    # Assert: подвійна крапка в кінці зводиться до однієї, а розбір не застрягає на крапках
    assert teacher == "Г.М. Куцак"
    assert subject.startswith("Дисципліна")
    assert elapsed < 1


@pytest.mark.parametrize(
    "text,expected",
    [("3-403б", ("3", "403б")), ("9-17А", ("9", "17а")), ("1-309онлайн", ("1", "309")), ("1-310/Б", ("1", "310"))],
)
def test_room_letter_suffix_is_kept_but_notes_are_not(text, expected):
    assert parse_room(text) == (expected, False)


# --- Захист від непідтримуваних і шкідливих файлів (REL-002) ---


@pytest.mark.req("REL-002")
def test_old_doc_format_is_rejected_with_advice_to_save_as_docx():
    old_word = bytes.fromhex("d0cf11e0a1b11ae1") + b"\x00" * 512

    with pytest.raises(SazParseError, match=r"\.doc.*збережіть як \.docx"):
        parse_schedule_file(old_word)


@pytest.mark.req("REL-002")
@pytest.mark.parametrize(
    "content,message",
    [
        (b"PK\x03\x04 not really a zip", "не документ Word"),
        (b"", "Таблицю розкладу САЗ не знайдено"),  # порожній файл розбирається як HTML без таблиці
    ],
)
def test_broken_files_are_rejected_with_clear_error(content, message):
    with pytest.raises(SazParseError, match=message):
        parse_schedule_file(content)


@pytest.mark.req("REL-002")
def test_zip_without_word_document_is_rejected():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("readme.txt", "не розклад")

    with pytest.raises(SazParseError, match="не документ Word"):
        parse_schedule_file(buffer.getvalue())


@pytest.mark.req("REL-002")
def test_xml_with_doctype_is_rejected_before_parsing():
    xml = (
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>'
    )

    with pytest.raises(SazParseError, match="DOCTYPE"):
        parse_schedule_file(make_docx([], [], xml=xml))


@pytest.mark.req("REL-002")
def test_too_large_document_is_rejected(monkeypatch):
    monkeypatch.setattr(saz_docx, "MAX_DOCUMENT_XML_BYTES", 200)

    with pytest.raises(SazParseError, match="завеликий"):
        parse_schedule_file(history_like_docx())


@pytest.mark.req("REL-002")
def test_huge_horizontal_merge_is_rejected():
    rows = [[cell("Час"), cell("Дисципліна, викладач", span=1000)]]

    with pytest.raises(SazParseError, match="колонок"):
        parse_schedule_file(make_docx([], rows))


def test_word_file_without_schedule_table_is_rejected():
    with pytest.raises(SazParseError, match="не знайдено таблицю розкладу"):
        parse_schedule_file(make_docx(["Графік навчального процесу"], [[cell("Тиждень"), cell("Дні")]]))
