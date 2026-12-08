const BELL_SCHEDULE = [
    { num: 1, start: '08:30', end: '09:50' },
    { num: 2, start: '10:00', end: '11:20' },
    { num: 3, start: '11:40', end: '13:00' },
    { num: 4, start: '13:30', end: '14:50' },
    { num: 5, start: '15:00', end: '16:20' },
    { num: 6, start: '16:30', end: '17:50' },
    { num: 7, start: '18:00', end: '19:20' }
];

function toMinutes(timeStr) {
    const [hours, minutes] = timeStr.split(':').map(Number);
    return hours * 60 + minutes;
}

function renderBellSchedule() {
    const grid = document.getElementById('bells-grid');
    const statusBadge = document.getElementById('bells-status-badge');
    if (!grid) return;

    const now = new Date();
    const nowMinutes = now.getHours() * 60 + now.getMinutes();

    let currentSlot = null;
    let nextSlot = null;

    for (const slot of BELL_SCHEDULE) {
        const startMin = toMinutes(slot.start);
        const endMin = toMinutes(slot.end);

        if (nowMinutes >= startMin && nowMinutes < endMin) {
            currentSlot = slot;
            break;
        }
        if (nowMinutes < startMin && !nextSlot) {
            nextSlot = slot;
        }
    }

    grid.replaceChildren();

    BELL_SCHEDULE.forEach((slot) => {
        const endMin = toMinutes(slot.end);
        let stateClass = '';

        if (currentSlot && slot.num === currentSlot.num) {
            stateClass = ' is-current';
        } else if (!currentSlot && nextSlot && slot.num === nextSlot.num) {
            stateClass = ' is-next';
        } else if (nowMinutes >= endMin) {
            stateClass = ' is-past';
        }

        grid.append(el('div', { className: `bell-slot${stateClass}` }, [
            el('span', { className: 'bell-slot-num', text: `${slot.num} пара` }),
            el('span', { className: 'bell-slot-time', text: `${slot.start}–${slot.end}` })
        ]));
    });

    if (statusBadge) {
        statusBadge.classList.remove('period-badge--next');
        if (currentSlot) {
            const leftMin = toMinutes(currentSlot.end) - nowMinutes;
            statusBadge.textContent = `Зараз ${currentSlot.num} пара · залишилось ${leftMin} хв`;
            statusBadge.hidden = false;
        } else if (nextSlot) {
            const untilMin = toMinutes(nextSlot.start) - nowMinutes;
            statusBadge.textContent = untilMin <= 60
                ? `Перерва · ${nextSlot.num} пара через ${untilMin} хв`
                : `Наступна ${nextSlot.num} пара о ${nextSlot.start}`;
            statusBadge.classList.add('period-badge--next');
            statusBadge.hidden = false;
        } else {
            statusBadge.textContent = 'Пари на сьогодні завершено';
            statusBadge.hidden = false;
        }
    }
}

document.addEventListener('DOMContentLoaded', () => {
    // Розклад дзвінків із оновленням щохвилини
    if (document.getElementById('bells-grid')) {
        renderBellSchedule();
        setInterval(renderBellSchedule, 60000);
    }
});

/** Форматує локальну дату у YYYY-MM-DD (без зсуву UTC). */
function toLocalIsoDate(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}

/** Повертає дату неділі (кінця тижня) для переданої дати (тиждень: Пн–Нд). */
function getEndOfWeek(date) {
    const result = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const dayOfWeek = result.getDay(); // 0 = Нд, 1 = Пн, ..., 6 = Сб
    const daysUntilSunday = dayOfWeek === 0 ? 0 : 7 - dayOfWeek;
    result.setDate(result.getDate() + daysUntilSunday);
    return result;
}

function pluralizeLessons(count) {
    const mod10 = count % 10;
    const mod100 = count % 100;
    if (mod10 === 1 && mod100 !== 11) return 'пара';
    if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 'пари';
    return 'пар';
}

function formatDayHeading(isoDate, todayIso, tomorrowIso) {
    const dateObj = new Date(`${isoDate}T00:00:00`);
    const shortDate = new Intl.DateTimeFormat('uk-UA', {
        day: 'numeric',
        month: 'long'
    }).format(dateObj);

    if (isoDate === todayIso) return `Сьогодні · ${shortDate}`;
    if (isoDate === tomorrowIso) return `Завтра · ${shortDate}`;

    const weekday = new Intl.DateTimeFormat('uk-UA', { weekday: 'long' }).format(dateObj);
    const capitalized = weekday.charAt(0).toUpperCase() + weekday.slice(1);
    return `${capitalized} · ${shortDate}`;
}

function buildQuickActionTile({ href, icon, label, primary = false }) {
    return el('a', {
        className: primary ? 'quick-action-tile quick-action-tile--primary' : 'quick-action-tile',
        attrs: { href }
    }, [
        el('span', { className: 'quick-action-icon' }, [
            el('i', { className: icon })
        ]),
        el('span', { className: 'quick-action-label', text: label }),
        el('i', { className: 'fa-solid fa-chevron-right quick-action-chevron' })
    ]);
}

function buildLessonCard(lesson) {
    const roomBadge = lesson.room
        ? el('span', { className: 'badge badge-room' }, [
            el('i', { className: 'fa-solid fa-door-open' }),
            el('span', { text: `${lesson.room.number} (корп. ${lesson.room.building})` })
        ])
        : el('span', { className: 'badge badge-none', text: 'Без аудиторії' });

    const changedBadge = lesson.room_changed
        ? el('span', { className: 'badge badge-changed', text: 'Змінено' })
        : null;

    return el('a', {
        className: lesson.room_changed ? 'dashboard-lesson-card is-changed' : 'dashboard-lesson-card',
        attrs: {
            href: `/schedule/?date_from=${lesson.date}&date_to=${lesson.date}`
        }
    }, [
        el('div', { className: 'dashboard-lesson-time' }, [
            el('span', {
                className: 'dashboard-lesson-hours',
                text: `${(lesson.start_time || '').slice(0, 5)}–${(lesson.end_time || '').slice(0, 5)}`
            })
        ]),
        el('div', { className: 'dashboard-lesson-body' }, [
            el('div', {
                className: 'dashboard-lesson-subject',
                text: formatSubjectName(lesson.subject),
                attrs: { title: lesson.subject }
            }),
            el('div', { className: 'dashboard-lesson-meta' }, [
                el('span', { text: formatGroupName(lesson.group), attrs: { title: lesson.group } }),
                el('span', { text: lesson.teacher }),
                roomBadge,
                changedBadge
            ])
        ]),
        el('i', { className: 'fa-solid fa-chevron-right dashboard-lesson-arrow' })
    ]);
}

// Логіка для головного дашборду
document.addEventListener('unispace:user', async (event) => {
    const currentUser = event.detail;
    const dateEl = document.getElementById('dashboard-date');
    const actionsBox = document.getElementById('quick-actions');
    const lessonsBox = document.getElementById('dashboard-lessons');
    const periodBadge = document.getElementById('lessons-period-badge');

    if (!lessonsBox) return;

    // 1. Дата в першій картці зведення
    const now = new Date();
    const todayStr = new Intl.DateTimeFormat('uk-UA', {
        weekday: 'long',
        day: 'numeric',
        month: 'long'
    }).format(now);
    const formattedToday = todayStr.charAt(0).toUpperCase() + todayStr.slice(1);

    if (dateEl) {
        dateEl.textContent = `Сьогодні · ${formattedToday}`;
    }

    // 2. Генерація швидких дій
    if (actionsBox) {
        actionsBox.replaceChildren();

        actionsBox.append(buildQuickActionTile({
            href: '/schedule/',
            icon: 'fa-regular fa-calendar-days',
            label: 'Відкрити розклад',
            primary: true
        }));

        if (currentUser.role === 'teacher' || currentUser.role === 'dispatcher') {
            actionsBox.append(buildQuickActionTile({
                href: '/bookings/',
                icon: 'fa-solid fa-bookmark',
                label: 'Керування бронюваннями'
            }));

            const roomsUrl = actionsBox.dataset.roomsUrl || '/rooms/';
            actionsBox.append(buildQuickActionTile({
                href: roomsUrl,
                icon: 'fa-solid fa-magnifying-glass',
                label: 'Знайти аудиторію'
            }));
        }

        if (currentUser.role === 'dispatcher') {
            const sazImportUrl = actionsBox.dataset.sazImportUrl || '/saz-import/';
            actionsBox.append(buildQuickActionTile({
                href: sazImportUrl,
                icon: 'fa-solid fa-cloud-arrow-down',
                label: 'Імпорт розкладу із САЗ'
            }));
        }
    }

    // 3. Завантаження найближчих занять (поточний тиждень, а якщо порожньо — наступний тиждень)
    try {
        const todayIso = toLocalIsoDate(now);
        const tomorrowDate = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
        const tomorrowIso = toLocalIsoDate(tomorrowDate);

        const endOfCurrentWeek = getEndOfWeek(now);
        const endOfCurrentWeekIso = toLocalIsoDate(endOfCurrentWeek);

        const endOfNextWeek = new Date(endOfCurrentWeek);
        endOfNextWeek.setDate(endOfNextWeek.getDate() + 7);
        const endOfNextWeekIso = toLocalIsoDate(endOfNextWeek);

        const allItems = await UniSpaceApi.get(
            `schedule/?date_from=${todayIso}&date_to=${endOfNextWeekIso}`
        );

        const items = Array.isArray(allItems) ? allItems : [];
        const sortedItems = [...items].sort((a, b) =>
            `${a.date || ''} ${a.start_time || ''}`.localeCompare(`${b.date || ''} ${b.start_time || ''}`)
        );

        const thisWeekItems = sortedItems.filter((item) => item.date <= endOfCurrentWeekIso);
        const nextWeekItems = sortedItems.filter((item) => item.date > endOfCurrentWeekIso);

        lessonsBox.replaceChildren();

        let itemsToDisplay = [];
        let showingNextWeek = false;

        if (thisWeekItems.length > 0) {
            itemsToDisplay = thisWeekItems;
            if (periodBadge) {
                periodBadge.textContent = 'Цей тиждень';
                periodBadge.classList.remove('period-badge--next');
                periodBadge.hidden = false;
            }
        } else if (nextWeekItems.length > 0) {
            // Показуємо найближчий день із заняттями наступного тижня
            const nearestNextDate = nextWeekItems[0].date;
            itemsToDisplay = nextWeekItems.filter((item) => item.date === nearestNextDate);
            showingNextWeek = true;

            if (periodBadge) {
                periodBadge.textContent = 'Наступний тиждень';
                periodBadge.classList.add('period-badge--next');
                periodBadge.hidden = false;
            }
        } else if (periodBadge) {
            periodBadge.hidden = true;
        }

        if (!itemsToDisplay.length) {
            lessonsBox.append(el('div', { className: 'state-message' }, [
                el('i', { className: 'fa-regular fa-calendar-check' }),
                el('span', { text: 'На цей та наступний тиждень занять немає.' })
            ]));
        } else {
            if (showingNextWeek) {
                lessonsBox.append(el('div', { className: 'dashboard-week-hint' }, [
                    el('i', { className: 'fa-solid fa-circle-info' }),
                    el('span', { text: 'На цьому тижні занять більше немає. Найближчі пари на наступному тижні:' })
                ]));
            }

            // Групуємо заняття по днях
            const groupedByDate = new Map();
            itemsToDisplay.forEach((lesson) => {
                if (!groupedByDate.has(lesson.date)) {
                    groupedByDate.set(lesson.date, []);
                }
                groupedByDate.get(lesson.date).push(lesson);
            });

            groupedByDate.forEach((dayLessons, isoDate) => {
                const dayTitle = el('h3', {
                    className: isoDate === todayIso ? 'dashboard-day-title is-today' : 'dashboard-day-title',
                    text: formatDayHeading(isoDate, todayIso, tomorrowIso)
                });

                const groupEl = el('div', { className: 'dashboard-day-group' }, [
                    dayTitle,
                    ...dayLessons.map(buildLessonCard)
                ]);
                lessonsBox.append(groupEl);
            });
        }

        // 4. Зведення (сьогодні / до кінця тижня)
        if (['student', 'teacher', 'dispatcher'].includes(currentUser.role)) {
            const banner = document.getElementById('student-summary-banner');
            const todayCountEl = document.getElementById('summary-today-count');
            const weekCountEl = document.getElementById('summary-week-count');

            const todayCount = thisWeekItems.filter((lesson) => lesson.date === todayIso).length;
            const weekCount = thisWeekItems.length;

            if (todayCountEl) {
                todayCountEl.textContent = todayCount === 0
                    ? 'Немає занять'
                    : `${todayCount} ${pluralizeLessons(todayCount)}`;
            }

            if (weekCountEl) {
                weekCountEl.textContent = weekCount === 0
                    ? 'Занять більше немає'
                    : `${weekCount} ${pluralizeLessons(weekCount)}`;
            }

            if (banner) banner.hidden = false;
        }
    } catch (error) {
        lessonsBox.replaceChildren(
            el('div', { className: 'notice notice-error', text: UniSpaceApi.describeError(error) })
        );
    }
});
