/*
 * «Журнал аудиту» (диспетчер): GET /api/v1/audit-logs/ з фільтрами за дією й датами (FR-017, US-04).
 * Записи лише для читання: сторінка нічого не змінює. API повертає простий список без загальної кількості,
 * тому для сторінки запитуємо на 1 запис більше, ніж показуємо: так видно, чи є наступна сторінка.
 * Використовує UniSpaceApi та el() із api.js, а також initDatePicker() та setPickerDate() із datepicker.js.
 *
 * Примітка щодо використання ШІ: скрипт згенеровано ШІ (Claude).
 */
document.addEventListener('unispace:user', (event) => {
    const accessNotice = document.getElementById('access-notice');
    const filtersPanel = document.getElementById('audit-panel');
    const resultsPanel = document.getElementById('audit-results-panel');

    if (event.detail.role !== 'dispatcher') {
        accessNotice.hidden = false;
        accessNotice.className = 'notice notice-error';
        accessNotice.textContent = 'Журнал аудиту доступний лише диспетчеру.';
        filtersPanel.hidden = true;
        resultsPanel.hidden = true;
        return;
    }

    const PAGE_SIZE = 20;
    const ACTIONS = {
        room_changed: { label: 'Перенесення', badge: 'badge-changed', icon: 'fa-right-left' },
        cancelled: { label: 'Скасування', badge: 'badge-cancelled', icon: 'fa-calendar-xmark' },
    };

    const form = document.getElementById('audit-filters');
    const actionSelect = document.getElementById('filter-action');
    const dateFromInput = document.getElementById('filter-date-from');
    const dateToInput = document.getElementById('filter-date-to');
    const resetButton = document.getElementById('btn-reset');
    const refreshButton = document.getElementById('btn-refresh');
    const filterNotice = document.getElementById('filter-notice');
    const listBox = document.getElementById('audit-list');
    const pager = document.getElementById('audit-pager');
    const prevButton = document.getElementById('btn-prev');
    const nextButton = document.getElementById('btn-next');
    const pagerLabel = document.getElementById('pager-label');

    const dateTime = new Intl.DateTimeFormat('uk-UA', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Kyiv' });

    let offset = 0;
    let requestId = 0; // відповідь на застарілий запит ігноруємо, щоб швидкі кліки не перемішували сторінки

    initDatePicker(dateFromInput);
    initDatePicker(dateToInput);

    function showNotice(kind, text) {
        filterNotice.hidden = false;
        filterNotice.className = `notice notice-${kind}`;
        filterNotice.textContent = text;
    }

    function hideNotice() {
        filterNotice.hidden = true;
        filterNotice.textContent = '';
    }

    function roomLabel(room) {
        return `${room.number} (корпус ${room.building})`;
    }

    function userLabel(user) {
        return user.full_name || user.email;
    }

    // --- Таблиця ---

    function roomsCell(entry) {
        if (!entry.new_room) {
            // Скасування: нової аудиторії немає (new_room = null)
            const children = [el('span', { className: 'badge badge-none', text: 'Бронювання скасовано' })];
            if (entry.previous_room) {
                children.unshift(el('span', { text: roomLabel(entry.previous_room) }));
            }
            return el('td', {}, [el('div', { className: 'audit-rooms' }, children)]);
        }
        return el('td', {}, [el('div', { className: 'audit-rooms' }, [
            el('span', { text: entry.previous_room ? roomLabel(entry.previous_room) : '—' }),
            el('i', { className: 'fa-solid fa-arrow-right', attrs: { 'aria-label': 'змінено на' } }),
            el('strong', { text: roomLabel(entry.new_room) }),
        ])]);
    }

    function actionCell(entry) {
        const known = ACTIONS[entry.action];
        if (!known) {
            return el('td', {}, [el('span', { className: 'badge badge-none', text: entry.action })]);
        }
        return el('td', {}, [el('span', { className: `badge ${known.badge}` }, [
            el('i', { className: `fa-solid ${known.icon}` }),
            el('span', { text: known.label }),
        ])]);
    }

    function entryRow(entry) {
        const subject = formatSubjectName(entry.subject);
        return el('tr', {}, [
            el('td', { text: dateTime.format(new Date(entry.created_at)) }),
            actionCell(entry),
            el('td', { text: subject, attrs: { title: entry.subject } }),
            el('td', { text: userLabel(entry.user), attrs: { title: entry.user.email } }),
            roomsCell(entry),
            entry.reason ? el('td', { text: entry.reason }) : el('td', { className: 'cell-muted', text: '—' }),
        ]);
    }

    function renderTable(entries) {
        const headers = ['Час', 'Дія', 'Заняття', 'Автор', 'Аудиторія', 'Причина'];
        listBox.replaceChildren(el('div', { className: 'table-scroll' }, [
            el('table', { className: 'data-table audit-table' }, [
                el('thead', {}, [el('tr', {}, headers.map((h) => el('th', { text: h })))]),
                el('tbody', {}, entries.map(entryRow)),
            ]),
        ]));
    }

    function renderEmpty() {
        listBox.replaceChildren(el('div', { className: 'state-message' }, [
            el('i', { className: 'fa-solid fa-clipboard-list' }),
            el('span', { text: 'Записів за обраними умовами немає.' }),
        ]));
    }

    function renderPager(hasNext) {
        const page = offset / PAGE_SIZE + 1;
        pager.hidden = page === 1 && !hasNext;
        pagerLabel.textContent = `Сторінка ${page}`;
        prevButton.disabled = offset === 0;
        nextButton.disabled = !hasNext;
    }

    // --- Запит ---

    function buildQuery() {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE + 1), offset: String(offset) });
        if (actionSelect.value) params.set('action', actionSelect.value);
        if (dateFromInput.value) params.set('date_from', dateFromInput.value);
        if (dateToInput.value) params.set('date_to', dateToInput.value);
        return params;
    }

    /** Помилку періоду показуємо одразу, не чекаючи відповіді 400 від бекенду. */
    function periodIsInvalid() {
        return Boolean(dateFromInput.value && dateToInput.value && dateFromInput.value > dateToInput.value);
    }

    async function loadEntries() {
        hideNotice();
        if (periodIsInvalid()) {
            showNotice('error', 'Початок періоду не може бути пізніше за його кінець.');
            return;
        }

        const currentRequest = ++requestId;
        listBox.setAttribute('aria-busy', 'true');
        try {
            const entries = await UniSpaceApi.get(`audit-logs/?${buildQuery()}`);
            if (currentRequest !== requestId) return;

            if (!entries.length && offset > 0) {
                // Записів на цій сторінці вже немає (наприклад, змінили фільтр): повертаємося на першу
                offset = 0;
                await loadEntries();
                return;
            }
            const hasNext = entries.length > PAGE_SIZE;
            const visible = entries.slice(0, PAGE_SIZE);
            if (visible.length) {
                renderTable(visible);
            } else {
                renderEmpty();
            }
            renderPager(hasNext);
        } catch (error) {
            if (currentRequest !== requestId) return;
            listBox.replaceChildren();
            pager.hidden = true;
            showNotice('error', `Не вдалося завантажити журнал: ${UniSpaceApi.describeError(error)}`);
        } finally {
            if (currentRequest === requestId) listBox.removeAttribute('aria-busy');
        }
    }

    // --- Події ---

    form.addEventListener('submit', (submitEvent) => {
        submitEvent.preventDefault();
        offset = 0;
        void loadEntries();
    });

    resetButton.addEventListener('click', () => {
        actionSelect.value = '';
        setPickerDate(dateFromInput, '');
        setPickerDate(dateToInput, '');
        offset = 0;
        void loadEntries();
    });

    refreshButton.addEventListener('click', () => void loadEntries());

    prevButton.addEventListener('click', () => {
        offset = Math.max(0, offset - PAGE_SIZE);
        void loadEntries();
    });

    nextButton.addEventListener('click', () => {
        offset += PAGE_SIZE;
        void loadEntries();
    });

    void loadEntries();
});
