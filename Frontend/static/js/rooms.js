/*
 * «Аудиторії» (викладач, диспетчер): довідник аудиторій із GET /api/v1/rooms/.
 * Показує корпус, місткість і обладнання аудиторії (FR-009): тип дошки, проєктор, комп'ютери.
 * Якщо обладнання немає, виводиться «Обладнання відсутнє», а не порожнє місце.
 * Використовує UniSpaceApi та el() із api.js; дані з API вставляються в DOM лише через textContent.
 * Диспетчер додає, редагує і видаляє аудиторії (POST /rooms/, PATCH /rooms/{id}/, DELETE /rooms/{id}/ FR-008).
 *
 * Примітка щодо використання ШІ: скрипт згенеровано ШІ (Claude) та доповнено (Gemini).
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
    const MAX_ROOM_CAPACITY = 150;
    const MIN_ROOM_CAPACITY = 8;
    const MIN_BUILDING = 1;
    const MAX_BUILDING = 9;
    const MAX_ROOM_NUMBER_LENGTH = 10;

    const pageNotice = document.getElementById('page-notice');
    const listBox = document.getElementById('rooms-list');
    const refreshButton = document.getElementById('btn-refresh');
    const roomQueryInput = document.getElementById('filter-room-query');
    const capacityInput = document.getElementById('filter-capacity');
    const projectorCheckbox = document.getElementById('filter-projector');
    const computersCheckbox = document.getElementById('filter-computers');
    const resetButton = document.getElementById('btn-reset');
    const pager = document.getElementById('rooms-pager');
    const prevButton = document.getElementById('btn-prev');
    const nextButton = document.getElementById('btn-next');
    const pagerLabel = document.getElementById('pager-label');
    const isDispatcher = role === 'dispatcher';
    const addButton = document.getElementById('btn-add-room');
    const formModal = document.getElementById('room-modal');
    const formTitle = document.getElementById('room-modal-title');
    const formNotice = document.getElementById('room-form-notice');
    const roomForm = document.getElementById('room-form');
    const fieldBuilding = document.getElementById('room-building');
    const fieldNumber = document.getElementById('room-number');
    const fieldCapacity = document.getElementById('room-capacity');
    const fieldBoardType = document.getElementById('room-board-type');
    const boardSelect = document.getElementById('board-type-select');
    const boardTrigger = document.getElementById('board-type-trigger');
    const boardLabel = boardSelect.querySelector('.custom-select__label');
    const boardOptions = boardSelect.querySelectorAll('.custom-select__option');
    const fieldProjector = document.getElementById('room-projector');
    const fieldComputers = document.getElementById('room-computers');
    const fieldAvailable = document.getElementById('room-available');
    const saveButton = document.getElementById('btn-room-save');
    const deleteModal = document.getElementById('delete-modal');
    const deleteText = document.getElementById('delete-room');
    const deleteConfirm = document.getElementById('btn-delete-confirm');

    const DEBOUNCE_MS = 300;

    let requestId = 0; // відповідь на застарілий запит ігноруємо
    let debounceTimer = null;
    let offset = 0;
    let editingRoom = null; // аудиторія у формі; null для нової
    let roomToDelete = null;

    function setBoardType(value) {
        fieldBoardType.value = value;
        const matched = [...boardOptions].find((opt) => opt.dataset.value === value) || boardOptions[0];
        boardLabel.textContent = matched.textContent;
        boardOptions.forEach((opt) => opt.classList.toggle('is-selected', opt === matched));
    }

    function closeBoardSelect() {
        boardSelect.classList.remove('is-open');
        boardTrigger.setAttribute('aria-expanded', 'false');
    }

    boardTrigger.addEventListener('click', () => {
        const isOpen = boardSelect.classList.toggle('is-open');
        boardTrigger.setAttribute('aria-expanded', String(isOpen));
    });

    boardOptions.forEach((option) => {
        option.addEventListener('click', () => {
            setBoardType(option.dataset.value);
            closeBoardSelect();
        });
    });

    document.addEventListener('click', (e) => {
        if (!boardSelect.contains(e.target)) closeBoardSelect();
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeBoardSelect();
    });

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

    function roomActions(room) {
        const editButton = el('button', { className: 'btn btn-outline', attrs: { type: 'button' } }, [
            el('i', { className: 'fa-solid fa-pen' }),
            el('span', { text: 'Редагувати' }),
        ]);
        editButton.addEventListener('click', () => openRoomForm(room));
        const deleteButton = el('button', { className: 'btn btn-ghost-danger', attrs: { type: 'button' } }, [
            el('i', { className: 'fa-solid fa-trash-can' }),
            el('span', { text: 'Видалити' }),
        ]);
        deleteButton.addEventListener('click', () => openDelete(room));

        return el('div', { className: 'room-actions' }, [editButton, deleteButton]);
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
            isDispatcher ? roomActions(room) : null,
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

    /** Одна цифра від 1 до 9 означає фільтр за корпусом; усе інше — пошук за номером аудиторії. */
    function isSingleBuildingQuery(rawQuery) {
        const buildingNumber = Number(rawQuery);
        return /^\d+$/.test(rawQuery) && buildingNumber >= MIN_BUILDING && buildingNumber <= MAX_BUILDING;
    }

    function filtersActive() {
        return Boolean(
            roomQueryInput.value.trim()
            || capacityInput.value.trim()
            || projectorCheckbox.checked
            || computersCheckbox.checked
        );
    }

    /** Місткість має бути цілим числом від 1; помилку показуємо одразу, не чекаючи відповіді 400. */
    function isInvalidIntFilter(input, min, max = Infinity) {
        const raw = input.value.trim();
        if (input.validity.badInput) return true;
        if (raw === '') return false;
        const value = Number(raw);
        return !Number.isInteger(value) || value < min || value > max;
    }

    /** Увімкнений фільтр обмежує вибірку, вимкнений параметр не передає взагалі. */
    function buildQuery() {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE + 1), offset: String(offset) });
        const roomQuery = roomQueryInput.value.trim();
        if (roomQuery) {
            if (isSingleBuildingQuery(roomQuery)) {
                params.set('building', roomQuery);
            } else {
                params.set('search', roomQuery);
            }
        }
        if (capacityInput.value.trim()) params.set('capacity', capacityInput.value.trim());
        if (projectorCheckbox.checked) params.set('projector_working', 'true');
        if (computersCheckbox.checked) params.set('has_computers', 'true');
        return params;
    }

    // --- Створення й редагування (диспетчер, FR-008) ---

    function setModal(modal, open) {
        modal.classList.toggle('active', open);
    }

    function showFormNotice(text) {
        formNotice.hidden = false;
        formNotice.className = 'notice notice-error';
        formNotice.textContent = text;
    }

    function openRoomForm(room = null) {
        editingRoom = room;
        formTitle.textContent = room ? `Редагувати аудиторію ${room.number}` : 'Нова аудиторія';
        fieldBuilding.value = room?.building ?? '';
        fieldNumber.value = room?.number ?? '';
        fieldCapacity.value = room?.capacity ?? '';
        setBoardType(room?.board_type ?? '');
        closeBoardSelect();
        fieldProjector.checked = room?.projector_working ?? false;
        fieldComputers.checked = room?.has_computers ?? false;
        fieldAvailable.checked = room?.is_available ?? true;
        formNotice.hidden = true;
        setModal(formModal, true);
        fieldBuilding.focus();
    }

    function readRoomForm() {
        return {
            building: fieldBuilding.value.trim(),
            number: fieldNumber.value.trim(),
            capacity: Number(fieldCapacity.value),
            board_type: fieldBoardType.value.trim(),
            projector_working: fieldProjector.checked,
            has_computers: fieldComputers.checked,
            is_available: fieldAvailable.checked,
        };
    }

    /** Перевірки до запиту; решту (наприклад, дубль «корпус + номер») перевіряє бекенд і повертає 400. */
    function roomFormProblem(data) {
        const buildingNumber = Number(data.building);
        if (!data.building || !Number.isInteger(buildingNumber) || buildingNumber < MIN_BUILDING || buildingNumber > MAX_BUILDING) {
            return `Корпус має бути цілим числом від ${MIN_BUILDING} до ${MAX_BUILDING}.`;
        }
        if (!data.number) return 'Вкажіть номер аудиторії.';
        if (data.number.length > MAX_ROOM_NUMBER_LENGTH) {
            return `Номер аудиторії має містити не більше ${MAX_ROOM_NUMBER_LENGTH} символів.`;
        }
        if (!Number.isInteger(data.capacity) || data.capacity < MIN_ROOM_CAPACITY || data.capacity > MAX_ROOM_CAPACITY) {
            return `Місткість має бути цілим числом від ${MIN_ROOM_CAPACITY} до ${MAX_ROOM_CAPACITY}.`;
        }
        return null;
    }

    function openDelete(room) {
        roomToDelete = room;
        deleteText.textContent =
            `${roomLabel(room)}. Аудиторію, з якою повʼязані бронювання чи записи аудиту, видалити не вдасться.`;
        setModal(deleteModal, true);
    }

    // --- Запит ---

    async function loadRooms() {
        hideNotice();
        if (isInvalidIntFilter(capacityInput, 1)) {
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

    roomQueryInput.addEventListener('input', reloadSoon);
    capacityInput.addEventListener('input', reloadSoon);

    function reloadFromStart() {
        offset = 0;
        void loadRooms();
    }

    projectorCheckbox.addEventListener('change', reloadFromStart);
    computersCheckbox.addEventListener('change', reloadFromStart);
    resetButton.addEventListener('click', () => {
        clearTimeout(debounceTimer);
        roomQueryInput.value = '';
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

    if (isDispatcher) {
        addButton.hidden = false;
        addButton.addEventListener('click', () => openRoomForm());
        document.getElementById('btn-room-close').addEventListener('click', () => setModal(formModal, false));

        roomForm.addEventListener('submit', async (submitEvent) => {
            submitEvent.preventDefault();
            const data = readRoomForm();
            const problem = roomFormProblem(data);
            if (problem) {
                showFormNotice(problem);
                return;
            }

            const wasEditing = editingRoom !== null;
            saveButton.disabled = true;
            try {
                if (wasEditing) {
                    await UniSpaceApi.patch(`rooms/${editingRoom.id}/`, { json: data });
                } else {
                    await UniSpaceApi.post('rooms/', { json: data });
                }
                setModal(formModal, false);
                await loadRooms();
                showNotice('success', `Аудиторію ${data.number} ${wasEditing ? 'оновлено' : 'додано'}.`);
            } catch (error) {
                showFormNotice(`Не вдалося зберегти: ${UniSpaceApi.describeError(error)}`);
            } finally {
                saveButton.disabled = false;
            }
        });
        document.getElementById('btn-delete-back').addEventListener('click', () => setModal(deleteModal, false));
        deleteConfirm.addEventListener('click', async () => {
            const room = roomToDelete;
            deleteConfirm.disabled = true;
            try {
                await UniSpaceApi.del(`rooms/${room.id}/`);
                setModal(deleteModal, false);
                await loadRooms();
                showNotice('success', `Аудиторію ${room.number} видалено.`);
            } catch (error) {
                // 409: з аудиторією повʼязані бронювання чи записи аудиту, текст приходить від бекенду
                setModal(deleteModal, false);
                showNotice('error', `Не вдалося видалити: ${UniSpaceApi.describeError(error)}`);
            } finally {
                deleteConfirm.disabled = false;
            }
        });
    }

    refreshButton.addEventListener('click', () => {
        void loadRooms();
    });
    void loadRooms();
});
