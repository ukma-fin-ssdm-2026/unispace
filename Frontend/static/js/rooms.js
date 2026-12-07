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

    const MAX_LIMIT = 200; // найбільше, що дозволяє API; сторінки з'являться в окремому коміті

    const pageNotice = document.getElementById('page-notice');
    const listBox = document.getElementById('rooms-list');
    const refreshButton = document.getElementById('btn-refresh');

    let requestId = 0; // відповідь на застарілий запит ігноруємо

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
        listBox.replaceChildren(el('div', { className: 'state-message' }, [
            el('i', { className: 'fa-solid fa-door-closed' }),
            el('span', { text: 'У довіднику ще немає аудиторій.' }),
        ]));
    }

    // --- Запит ---

    async function loadRooms() {
        hideNotice();
        const currentRequest = ++requestId;
        listBox.setAttribute('aria-busy', 'true');
        try {
            const rooms = await UniSpaceApi.get(`rooms/?limit=${MAX_LIMIT}`);
            if (currentRequest !== requestId) return;
            if (rooms.length) {
                renderRooms(rooms);
            } else {
                renderEmpty();
            }
        } catch (error) {
            if (currentRequest !== requestId) return;
            listBox.replaceChildren();
            showNotice('error', `Не вдалося завантажити аудиторії: ${UniSpaceApi.describeError(error)}`);
        } finally {
            if (currentRequest === requestId) listBox.removeAttribute('aria-busy');
        }
    }

    refreshButton.addEventListener('click', () => {
        void loadRooms();
    });
    void loadRooms();
});
