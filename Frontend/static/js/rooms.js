/*
 * «Аудиторії» (викладач, диспетчер): довідник аудиторій із GET /api/v1/rooms/.
 * Показує корпус, місткість і обладнання аудиторії (FR-009): тип дошки, проєктор, комп'ютери.
 * Якщо обладнання немає, виводиться «Обладнання відсутнє», а не порожнє місце.
 * Використовує UniSpaceApi та el() із api.js; дані з API вставляються в DOM лише через textContent.
 *
 * Примітка щодо використання ШІ: скрипт згенеровано ШІ (Claude).
 */
document.addEventListener('unispace:user', (event) => {
    const role = event.detail?.role;
    const accessNotice = document.getElementById('access-notice');
    const roomsContent = document.getElementById('rooms-content');

    if (role !== 'teacher' && role !== 'dispatcher') {
        accessNotice.hidden = false;
        accessNotice.className = 'notice notice-error';
        accessNotice.textContent = 'Довідник аудиторій доступний викладачам і диспетчерам.';
        roomsContent.hidden = true;
        return;
    }

    const PAGE_SIZE = 20;

    const pageNotice = document.getElementById('page-notice');
    const listBox = document.getElementById('rooms-list');
    const refreshButton = document.getElementById('btn-refresh');
    const buildingInput = document.getElementById('filter-building');
    const capacityInput = document.getElementById('filter-capacity');
    const projectorCheckbox = document.getElementById('filter-projector');
    const computersCheckbox = document.getElementById('filter-computers');
    const resetButton = document.getElementById('btn-reset');
    const pager = document.getElementById('rooms-pager');
    const prevButton = document.getElementById('btn-prev');
    const nextButton = document.getElementById('btn-next');
    const pagerLabel = document.getElementById('pager-label');

    const DEBOUNCE_MS = 300;

    let requestId = 0; // відповідь на застарілий запит ігноруємо
    let debounceTimer = null;
    let offset = 0;

    // --- Сповіщення ---

    function showNotice(kind, text) {
        pageNotice.hidden = false;
        pageNotice.className = `notice notice-${kind}`;
        pageNotice.textContent = text;
    }

    function hideNotice() {
        pageNotice.hidden = true;
        pageNotice.textContent = '';
    }

    // --- Відображення ---

    function roomLabel(room) {
        return `${room.number} (корпус ${room.building})`;
    }

    /** Обладнання аудиторії для картки. Порожній масив означає, що обладнання відсутнє (FR-009). */
    function equipmentOf(room) {
        const items = [];
        if (room.board_type) items.push({ icon: 'fa-chalkboard', text: `Дошка: ${room.board_type}` });
        if (room.projector_working) items.push({ icon: 'fa-video', text: 'Проєктор' });
        if (room.has_computers) items.push({ icon: 'fa-computer', text: "Комп'ютери" });
        return items;
    }

    function roomCard(room) {
        const equipment = equipmentOf(room);
        const equipmentBox = equipment.length
            ? el('div', { className: 'room-equipment' }, equipment.map((item) => el('span', { className: 'equipment-chip' }, [
                el('i', { className: `fa-solid ${item.icon}` }),
                el('span', { text: item.text }),
            ])))
            : el('div', { className: 'room-equipment is-empty', text: 'Обладнання відсутнє' });

        const badges = [
            el('span', { className: 'badge badge-room' }, [
                el('i', { className: 'fa-solid fa-users' }),
                el('span', { text: `${room.capacity} місць` }),
            ]),
        ];
        if (!room.is_available) {
            badges.push(el('span', { className: 'badge badge-none', text: 'Недоступна' }));
        }

        return el('div', { className: room.is_available ? 'room-card' : 'room-card is-unavailable' }, [
            el('div', { className: 'room-card-head' }, [
                el('div', {}, [
                    el('div', { className: 'room-title', text: room.number }),
                    el('div', { className: 'room-building', text: `Корпус ${room.building}` }),
                ]),
                el('div', { className: 'room-badges' }, badges),
            ]),
            equipmentBox,
        ]);
    }

    function renderRooms(rooms) {
        listBox.replaceChildren(el('div', { className: 'rooms-grid' }, rooms.map(roomCard)));
    }

    function renderEmpty() {
        const text = filtersActive() ? 'Аудиторій за обраними умовами немає.' : 'У довіднику ще немає аудиторій.';
        listBox.replaceChildren(el('div', { className: 'state-message' }, [
            el('i', { className: 'fa-solid fa-door-closed' }),
            el('span', { text }),
        ]));
    }


    function renderPager(hasNext) {
        const page = offset / PAGE_SIZE + 1;
        pager.hidden = page === 1 && !hasNext;
        pagerLabel.textContent = `Сторінка ${page}`;
        prevButton.disabled = offset === 0;
        nextButton.disabled = !hasNext;
    }


    // --- Фільтри (FR-018) ---

    function filtersActive() {
        return Boolean(
            buildingInput.value.trim() || capacityInput.value.trim() || projectorCheckbox.checked || computersCheckbox.checked
        );
    }

    /** Місткість має бути цілим числом від 1; помилку показуємо одразу, не чекаючи відповіді 400. */
    function capacityIsInvalid() {
        const raw = capacityInput.value.trim();
        if (capacityInput.validity.badInput) return true;
        if (raw === '') return false;
        const value = Number(raw);
        return !Number.isInteger(value) || value < 1;
    }

    /** Увімкнений фільтр обмежує вибірку, вимкнений параметр не передає взагалі. */
    function buildQuery() {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE + 1), offset: String(offset) });
        const building = buildingInput.value.trim();
        if (building) params.set('building', building);
        if (capacityInput.value.trim()) params.set('capacity', capacityInput.value.trim());
        if (projectorCheckbox.checked) params.set('projector_working', 'true');
        if (computersCheckbox.checked) params.set('has_computers', 'true');
        return params;
    }


    // --- Запит ---

    async function loadRooms() {
        hideNotice();
        if (capacityIsInvalid()) {
            showNotice('error', 'Мінімальна місткість має бути цілим числом від 1.');
            return;
        }
        const currentRequest = ++requestId;
        listBox.setAttribute('aria-busy', 'true');
                try {
            const rooms = await UniSpaceApi.get(`rooms/?${buildQuery()}`);
            if (currentRequest !== requestId) return;

            if (!rooms.length && offset > 0) {
                // Сторінка спорожніла (змінили фільтр або видалили останню аудиторію): ідемо на попередню
                offset = Math.max(0, offset - PAGE_SIZE);
                await loadRooms();
                return;
            }
            const hasNext = rooms.length > PAGE_SIZE;
            const visible = rooms.slice(0, PAGE_SIZE);
            if (visible.length) {
                renderRooms(visible);
            } else {
                renderEmpty();
            }
            renderPager(hasNext);
        } catch (error) {
            if (currentRequest !== requestId) return;
            listBox.replaceChildren();
            pager.hidden = true;
            showNotice('error', `Не вдалося завантажити аудиторії: ${UniSpaceApi.describeError(error)}`);
        } finally {
            if (currentRequest === requestId) listBox.removeAttribute('aria-busy');
        }
    }

    function reloadSoon() {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(() => {
            offset = 0;
            void loadRooms();
        }, DEBOUNCE_MS);
    }

    buildingInput.addEventListener('input', reloadSoon);
    capacityInput.addEventListener('input', reloadSoon);
    function reloadFromStart() {
        offset = 0;
        void loadRooms();
    }
    projectorCheckbox.addEventListener('change', reloadFromStart);
    computersCheckbox.addEventListener('change', reloadFromStart);
    resetButton.addEventListener('click', () => {
        clearTimeout(debounceTimer);
        buildingInput.value = '';
        capacityInput.value = '';
        projectorCheckbox.checked = false;
        computersCheckbox.checked = false;
        reloadFromStart();
    });


    prevButton.addEventListener('click', () => {
        offset = Math.max(0, offset - PAGE_SIZE);
        void loadRooms();
    });
    nextButton.addEventListener('click', () => {
        offset += PAGE_SIZE;
        void loadRooms();
    });


    refreshButton.addEventListener('click', () => {
        void loadRooms();
    });
    void loadRooms();
});
