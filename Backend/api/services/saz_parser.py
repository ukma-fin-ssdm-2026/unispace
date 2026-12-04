"""
Парсер розкладу САЗ НаУКМА (FR-004): адаптер, ізольований від бази даних (A-001, R-001).

САЗ не має публічного API і показує розклад лише після входу, тому UniSpace не завантажує сторінку сам,
а розбирає файл, який завантажує диспетчер:
- збережену HTML-сторінку попереднього перегляду розкладу (my.ukma.edu.ua/schedule/preview/...);
- або файл розкладу факультету у форматі Word (.docx) - його таблицю читає saz_docx.

В обох випадках це таблиця з колонками «День | Час | Дисципліна, викладач | Група | Тижні | Аудиторія»
(назви можуть відрізнятися: «Тиждень», «Ауд.», порожня клітинка замість «День»), дні й час об'єднано по вертикалі.
Колонки знаходяться за назвами в заголовку, тож об'єднані по горизонталі клітинки (як у файлах факультетів)
не зсувають розбір. Старий формат Word (.doc) відхиляється з порадою зберегти файл як .docx.

Парсер використовує лише стандартну бібліотеку (html.parser, zipfile, xml.etree), щоб не додавати залежностей.
Якщо розмітка зміниться так, що таблицю розкладу не знайдено, кидається SazParseError:
імпорт тоді не змінює вже імпортовані дані (REL-002).

Примітка щодо використання ШІ: модуль згенеровано ШІ (Claude) за збереженою сторінкою САЗ;
поведінку перевіряють тести test_saz_parser.py на анонімізованій фікстурі.
"""

import re
from dataclasses import dataclass, field
from datetime import time
from html.parser import HTMLParser

DAYS = {"понеділок": 0, "вівторок": 1, "середа": 2, "четвер": 3, "пятниця": 4, "субота": 5, "неділя": 6}
LECTURE = "лекція"
# Позначки групи, які означають усіх студентів потоку, тобто лекційний потік.
LECTURE_ALIASES = {LECTURE, "всі", "усі", "потік"}
# Назви колонок у заголовку таблиці: ключ - поле рядка розкладу, значення - допустимі назви (без крапок).
COLUMN_NAMES = {
    "day": ("день",),
    "time": ("час",),
    "subject": ("дисципліна", "дисципліна, викладач"),
    "group": ("група",),
    "weeks": ("тижні", "тиждень"),
    "room": ("аудиторія", "ауд"),
}
REQUIRED_COLUMNS = {"time", "subject", "group", "weeks", "room"}

# Текст клітинок уже нормалізовано (пробіли зведено до одного), тож у шаблонах достатньо « ?» замість «\s*»;
# квантифікатори обмежено, щоб уникнути надлінійного перебору (SonarCloud python:S5852).
_TIME_RANGE = re.compile(r"(\d{1,2})[:.](\d{2}) ?[-–] ?(\d{1,2})[:.](\d{2})")
# Номер аудиторії може мати літеру («3-403б», «9-17а»), але «309онлайн» - це аудиторія 309 і примітка.
_ROOM = re.compile(r"(\d{1,3}) ?- ?(\d{1,4}(?:[а-яіїєґa-z](?![а-яіїєґa-z]))?)")
_SURNAME = r"[А-ЯІЇЄҐ][а-яіїєґ'’ʼ`-]{1,40}"
_INITIALS = r"[А-ЯІЇЄҐ]\. ?(?:[А-ЯІЇЄҐ]\.?)?"  # «В.С.», «Я.», «Ю.О» (без останньої крапки)
# Посада перед ПІБ: «ст. викл.», «ст.викл.» (зокрема з латинською «c»), «викл.», «доц.», «проф.», «асист.».
_TITLE = r"(?:[сc]т\. ?викл\.|викл\.|доц\.|проф\.|асист\.)"
_TEACHER_INITIALS_FIRST = re.compile(rf"({_INITIALS}) ?({_SURNAME})\.?$")  # «В.С. Проценко», «Я. Абсалямова»
_TEACHER_SURNAME_FIRST = re.compile(rf"({_SURNAME}) ({_INITIALS})\.*$")  # «Піроженко І.Д.»
_TEACHER_FULL_NAME_LINE = re.compile(rf"^(?:{_TITLE} ?)?{_SURNAME} {_SURNAME}$")  # окремий рядок «Денис Азаров»
_SUBJECT_TAIL = re.compile(rf"(?:[ ,/–-]|{_TITLE})+$", re.IGNORECASE)
_VACANCY = re.compile(r" ?вакансія$", re.IGNORECASE)
_SPECIALTY = re.compile(r"Спеціальність ?[\"«“]([^\"»”]{1,150})[\"»”] ?,? ?(\d{1,2}) ?р\.? ?н", re.IGNORECASE)
# Запасний варіант для файлів факультетів без рядка «Спеціальність»: освітня програма і рік навчання.
_PROGRAM = re.compile(r"Освітня програма ?[\"«“]?([^\"«»“”]{1,150}?)[\"»”]? ?,? ?рівень", re.IGNORECASE)
_STUDY_YEAR = re.compile(r"(\d{1,2}) ?(?:рік|р\.) ?навчан|БП ?- ?(\d{1,2})|(\d{1,2}) ?р\. ?н", re.IGNORECASE)
_DOC_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")  # старий двійковий формат Word (.doc)
_ONLINE_ONLY = {"дистанційно", "онлайн"}

# Межі rowspan/colspan (REL-H04): у справжніх сторінках САЗ rowspan до ~20 (день), colspan до 6 (ширина таблиці).
# Запас у кілька разів, але без можливості роздути сітку до мільйонів клітинок.
MAX_ROWSPAN = 200
MAX_COLSPAN = 20


# Межі номерів тижнів (REL-H06): у семестрі близько 16 навчальних тижнів, 30 - з запасом.
MIN_WEEK = 1
MAX_WEEK = 30


class SazParseError(ValueError):
    """Файл не схожий на розклад: таблицю, заголовок чи спеціальність не знайдено або формат не підтримується."""


@dataclass(frozen=True)
class ScheduleEntry:
    """Один рядок розкладу: заняття, що повторюється в зазначені тижні."""

    weekday: int  # 0 - понеділок
    start: time
    end: time
    subject: str
    teacher: str  # «В.С. Проценко»; порожньо, якщо викладача не вказано
    group: str  # «лекція» або номер практичної групи
    weeks: tuple
    room_raw: str
    room: tuple | None  # (корпус, номер у корпусі), напр. ("1", "223"); None - дистанційно або не розпізнано
    online_only: bool


@dataclass
class ParsedSchedule:
    specialty: str
    year: int
    entries: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


class _TableCollector(HTMLParser):
    """Збирає таблиці як списки рядків клітинок (текст, rowspan, colspan)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self._row, self._cell, self._depth = [], None, None, 0
        self.texts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self._depth += 1
            self.tables.append([])
        elif tag == "tr" and self._depth:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            span = (_span(attrs, "rowspan", MAX_ROWSPAN), _span(attrs, "colspan", MAX_COLSPAN))
            self._cell = [[], span]
        elif tag == "br" and self._cell is not None:
            self._cell[0].append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            text = re.sub(r"\s+", " ", "".join(self._cell[0]).replace("\xa0", " ")).strip()
            self._row.append((text, *self._cell[1]))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._cell is not None:
            self._cell[0].append(data)
        else:
            self.texts.append(data)


def _span(attrs, name, limit):
    """
    Значення rowspan/colspan з HTML (REL-H04). Швидка відмова: нечисловий, нульовий, від'ємний або завеликий
    атрибут зсунув би дні й час у наступних рядках, тож замість хибного розкладу сторінку відхиляємо.
    """
    raw = (attrs.get(name) or "1").strip()
    if not raw.isdigit() or not 1 <= int(raw) <= limit:
        raise SazParseError(f"Некоректний атрибут {name}=«{raw[:20]}» у таблиці розкладу (дозволено 1–{limit})")
    return int(raw)


def _expand_spans(rows):
    """Розгортає rowspan/colspan у прямокутну сітку тексту."""
    grid, pending = [], {}
    for row in rows:
        out, col, cells = [], 0, iter(row)
        cell = next(cells, None)
        while cell is not None or col in pending:
            if col in pending:
                left, text = pending[col]
                out.append(text)
                if left > 1:
                    pending[col] = (left - 1, text)
                else:
                    del pending[col]
                col += 1
                continue
            text, rowspan, colspan = cell
            for offset in range(colspan):
                value = text if offset == 0 else ""
                out.append(value)
                if rowspan > 1:
                    pending[col] = (rowspan - 1, value)
                col += 1
            cell = next(cells, None)
        grid.append(out)
    return grid


def _normalize(text):
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _day_index(text):
    key = re.sub(r"[\s'’ʼ`]", "", text).lower()  # «П'ятниця», «П `ятниця»
    return DAYS.get(key)


def parse_weeks(text):
    """«2-12» -> (2, ..., 12); «1,3,5-7» -> (1, 3, 5, 6, 7). Нерозпізнане або поза межами семестру -> ValueError."""
    weeks = set()
    for part in re.split(r"[,;]", text):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", part)
        if match:
            first, last = int(match.group(1)), int(match.group(2))
            if first > last:
                raise ValueError(f"Некоректний діапазон тижнів: {text}")
            _check_week_bounds(first, last, text)  # до range(): величезний діапазон не створюється взагалі
            weeks.update(range(first, last + 1))
        elif part.isdigit():
            _check_week_bounds(int(part), int(part), text)
            weeks.add(int(part))
        else:
            raise ValueError(f"Не вдалося розпізнати тижні: {text}")
    if not weeks:
        raise ValueError("Тижні не вказано")
    return tuple(sorted(weeks))


def _check_week_bounds(first, last, text):
    """REL-H06: номери тижнів лише в межах семестру; інакше ValueError (рядок розкладу піде в попередження)."""
    if first < MIN_WEEK or last > MAX_WEEK:
        raise ValueError(f"Номер тижня поза межами {MIN_WEEK}-{MAX_WEEK}: {text}")


def parse_room(text):
    """«1-225 /онлайн» -> (('1', '225'), False); «Дистанційно» -> (None, True); «10к» -> (None, False)."""
    normalized = _normalize(text).lower()
    match = _ROOM.search(normalized)
    if match:
        return (match.group(1), match.group(2)), False
    return None, normalized in _ONLINE_ONLY


def split_subject_and_teacher(text):
    """
    Розділяє клітинку «Дисципліна, викладач» на назву дисципліни і викладача («В.С. Проценко»).

    Підтримувані записи:
    - «Функціональне програмування, доц. В.С. Проценко» (САЗ);
    - «Англійська мова<табуляція>доц. Я. Абсалямова», «Політична економія<новий рядок>ст.викл. Палієнко Т.П.»
      і «Англійська мова ст. викл. Піроженко І.Д.» (файли факультетів; прізвище перед ініціалами
      зводиться до того самого вигляду «Т.П. Палієнко»);
    - «Вступна лекція<новий рядок>Сергій Квіт» - повне ім'я окремим рядком;
    - «Англійська мова Вакансія» - викладача ще не призначено.
    """
    lines = [_normalize(line) for line in re.split(r"[\n\t]", text)]
    lines = [line for line in lines if line]
    if not lines:
        return "", ""
    joined = " ".join(lines)
    if joined.endswith(".."):
        # «Куцак Г.М..» → «Куцак Г.М.»; без регулярного виразу, бо r"\.{2,}$" на довгому ланцюжку крапок
        # перебирає кожну крапку заново (квадратичний час, правило SonarCloud про backtracking)
        joined = joined.rstrip(".") + "."

    for pattern, initials_group, surname_group in (
        (_TEACHER_INITIALS_FIRST, 1, 2),
        (_TEACHER_SURNAME_FIRST, 2, 1),
    ):
        match = pattern.search(joined)
        if match:
            initials = "".join(f"{letter}." for letter in re.findall(r"[А-ЯІЇЄҐ]", match.group(initials_group)))
            subject = _SUBJECT_TAIL.sub("", joined[: match.start()])
            if subject:
                return subject, f"{initials} {match.group(surname_group)}"

    if len(lines) > 1 and _TEACHER_FULL_NAME_LINE.match(lines[-1]):
        teacher = re.sub(rf"^{_TITLE} ?", "", lines[-1], flags=re.IGNORECASE)
        return _SUBJECT_TAIL.sub("", " ".join(lines[:-1])), teacher
    return _VACANCY.sub("", joined), ""


def _parse_time(text):
    match = _TIME_RANGE.search(text)
    if not match:
        return None

    h1, m1, h2, m2 = (int(value) for value in match.groups())
    try:
        start = time(h1, m1)
        end = time(h2, m2)
    except ValueError as error:
        raise SazParseError(f"Некоректний час заняття «{text}»: години мають бути 0–23, хвилини — 0–59") from error

    if end <= start:
        raise SazParseError(f"Некоректний час заняття «{text}»: час завершення має бути пізніше за час початку")
    return start, end


def parse_schedule_file(content):
    """
    Розбирає завантажений файл розкладу. Тип визначається за вмістом, а не за розширенням:
    - .docx (zip-архів) - таблиця з документа Word (saz_docx);
    - .doc (старий двійковий формат Word) - відхиляється з порадою зберегти як .docx;
    - інакше - HTML-сторінка САЗ; невалідні байти UTF-8 замінюються, а не валять імпорт.
    """
    if isinstance(content, str):
        return parse_schedule(content)
    if content.startswith(_DOC_SIGNATURE):
        raise SazParseError(
            "Старий формат Word (.doc) не підтримується: відкрийте файл у Word "
            "і збережіть як .docx (Файл → Зберегти як)"
        )
    if content.startswith(b"PK"):
        return parse_docx_schedule(content)
    return parse_schedule(content.decode("utf-8", errors="replace"))


def parse_docx_schedule(data):
    """Повертає ParsedSchedule з таблиці розкладу у файлі Word (.docx)."""
    from .saz_docx import DocxReadError, read_tables

    try:
        tables = read_tables(data)
    except DocxReadError as error:
        raise SazParseError(str(error)) from error
    for context, rows in tables:
        for header_index, header in enumerate(rows):
            columns = _header_columns([cell.text for cell in header])
            if columns is None:
                continue
            before_header = " ".join(cell.text for row in rows[:header_index] for cell in row if cell.text)
            records = (
                (number, _docx_row_values(row, header, columns))
                for number, row in enumerate(rows[header_index + 1 :], start=header_index + 2)
            )
            return _build_schedule(records, f"{context} {before_header}")
    raise SazParseError("У файлі Word не знайдено таблицю розкладу: заголовок «День | Час | Дисципліна, викладач ...»")


def _docx_row_values(row, header, columns):
    """
    Значення полів рядка Word. Ширина клітинок у рядках буває різною («Група» в заголовку займає 3 колонки,
    а в рядку - 1), тож якщо клітинок у рядку стільки ж, скільки потрібних колонок у заголовку, їх зіставляють
    за порядком; інакше - за колонкою сітки, з якої починається відповідна клітинка заголовка.
    """
    used = max(columns.values()) + 1  # у заголовку бувають зайві порожні клітинки праворуч
    if used <= len(row) <= len(header):
        return {key: row[index].text for key, index in columns.items()}
    values = {}
    for key, index in columns.items():
        start = header[index].start
        values[key] = next((cell.text for cell in row if cell.start <= start < cell.start + cell.span), "")
    return values


def parse_schedule(html):
    """Повертає ParsedSchedule зі сторінки попереднього перегляду розкладу САЗ."""
    collector = _TableCollector()
    collector.feed(html)

    for table in collector.tables:
        grid = _expand_spans(table)
        found = _locate_header(grid)
        if found is not None:
            header_index, columns = found
            context = " ".join(_normalize(cell) for row in grid[:header_index] for cell in row if cell)
            width = max(columns.values()) + 1
            records = (
                (number, {key: (row + [""] * width)[index] for key, index in columns.items()})
                for number, row in enumerate(grid[header_index + 1 :], start=header_index + 2)
            )
            return _build_schedule(records, context)
    raise SazParseError("Таблицю розкладу САЗ не знайдено: заголовок «День | Час | Дисципліна, викладач ...»")


def _header_columns(row):
    """Номери колонок за назвами в рядку заголовка або None, якщо це не заголовок розкладу."""
    names = [_normalize(cell).lower().rstrip(".") for cell in row]
    columns = {}
    for index, name in enumerate(names):
        for key, allowed in COLUMN_NAMES.items():
            if key not in columns and name in allowed:
                columns[key] = index
    if not REQUIRED_COLUMNS <= columns.keys():
        return None
    if "day" not in columns:
        # У файлах факультетів над колонкою днів буває порожня клітинка: тоді це колонка зліва від «Час».
        day = columns["time"] - 1
        if day < 0 or names[day]:
            return None
        columns["day"] = day
    return columns


def _locate_header(grid):
    for index, row in enumerate(grid):
        columns = _header_columns(row)
        if columns is not None:
            return index, columns
    return None


def _detect_specialty(text):
    """Спеціальність і рік навчання із заголовка розкладу; якщо їх немає - освітня програма і рік."""
    text = _normalize(text)
    match = _SPECIALTY.search(text)
    if match:
        return _normalize(match.group(1)), int(match.group(2))
    program, year = _PROGRAM.search(text), _STUDY_YEAR.search(text)
    if program and year:
        return _normalize(program.group(1)), int(next(value for value in year.groups() if value))
    raise SazParseError("Не знайдено спеціальність (або освітню програму) і рік навчання в заголовку розкладу")


def _clean(text):
    """Прибирає зайві скісні риски з країв клітинки: «5 / » -> «5», «лекція / » -> «лекція»."""
    return _normalize(text).strip(" /")


def _group_label(text):
    """«лекція / » -> «лекція», «1ек» -> «1 ек» (у файлі пишуть і так, і «1 ек»), «всі» -> «лекція»."""
    group = re.sub(r"(\d)(?=[а-яіїєґa-z])", r"\1 ", _clean(text).lower())
    return LECTURE if not group or group in LECTURE_ALIASES else group


def _build_schedule(records, context):
    """Будує ParsedSchedule з рядків (номер_рядка, {поле: текст}) таблиці розкладу."""
    specialty, year = _detect_specialty(context)
    schedule = ParsedSchedule(specialty=specialty, year=year)

    current_weekday = None
    last_start = None

    for number, values in records:
        day, slot = _normalize(values["day"]), _normalize(values["time"])
        subject_cell, group = values["subject"], _group_label(values["group"])
        weeks_cell, room_cell = _clean(values["weeks"]), _clean(values["room"])
        if not _normalize(subject_cell):
            continue  # порожній слот
        weekday, times = _day_index(day), _parse_time(slot)
        if weekday is None and not day.strip() and times is not None and current_weekday is not None:
            if last_start is not None and times[0] < last_start and current_weekday < 6:
                current_weekday += 1
            weekday = current_weekday
        if weekday is None or times is None:
            schedule.warnings.append(f"Рядок {number}: не розпізнано день або час ({day!r}, {slot!r})")
            continue
        current_weekday = weekday
        last_start = times[0]
        try:
            weeks = parse_weeks(weeks_cell)
        except ValueError as error:
            schedule.warnings.append(f"Рядок {number}: {error}")
            continue
        subject, teacher = split_subject_and_teacher(subject_cell)
        room, online_only = parse_room(room_cell)
        schedule.entries.append(
            ScheduleEntry(
                weekday=weekday,
                start=times[0],
                end=times[1],
                subject=subject,
                teacher=teacher,
                group=group,
                weeks=weeks,
                room_raw=room_cell,
                room=room,
                online_only=online_only,
            )
        )
    return schedule
