/*
 * «Конфлікти» (диспетчер): звіт GET /conflicts/?status=… (US-09, FR-013), підбір аудиторії для одного із занять
 * GET /conflicts/{id}/alternatives/?lesson_id=… і розв'язання POST /conflicts/{id}/resolve/ (FR-014).
 * Використовує UniSpaceApi, el(), formatGroupName() і formatSubjectName() з api.js.
 *
 * Примітка щодо використання ШІ: скрипт згенеровано ШІ (Claude).
 */
document.addEventListener('unispace:user', (event) => {
    const listBox = document.getElementById('conflicts');
    const pageNotice = document.getElementById('page-notice');
    const statusFilter = document.getElementById('status-filter');

    if (event.detail.role !== 'dispatcher') {
        document.getElementById('conflict-toolbar').hidden = true;
        listBox.replaceChildren(el('div', { className: 'state-message' }, [
            el('i', { className: 'fa-solid fa-lock' }),
            el('span', { text: 'Конфлікти аудиторій доступні лише диспетчеру.' }),
        ]));
        return;
    }

    const modal = document.getElementById('resolve-modal');
    const lessonChoice = document.getElementById('lesson-choice');
    const roomList = document.getElementById('room-list');
    const resolveNotice = document.getElementById('resolve-notice');
    const expandButton = document.getElementById('btn-expand');
    const reasonInput = document.getElementById('resolve-reason');
    const confirmButton = document.getElementById('btn-resolve-confirm');

    let current = null; // конфлікт у відкритому вікні
    let selectedLesson = null;
    let selectedRoomId = null;

    const dayFormat = new Intl.DateTimeFormat('uk-UA', { weekday: 'long', day: 'numeric', month: 'long' });
    const timeFormat = new Intl.DateTimeFormat('uk-UA', { hour: '2-digit', minute: '2-digit' });
    const dateTimeFormat = new Intl.DateTimeFormat('uk-UA', { dateStyle: 'short', timeStyle: 'short' });

    function showNotice(box, kind, text) {
        box.hidden = false;
        box.className = `notice notice-${kind}`;
        box.textContent = text;
    }

    function hideNotice(box) {
        box.hidden = true;
        box.textContent = '';
    }

    function roomLabel(room) {
        return room ? `${room.number} (корпус ${room.building})` : 'без аудиторії';
    }

    function shortTime(value) {
        return value.slice(0, 5);
    }

    function lessonTitle(lesson) {
        return `${formatSubjectName(lesson.subject)} · ${formatGroupName(lesson.group)}`;
    }

    function overlapLabel(conflict) {
        const start = new Date(conflict.overlap_start);
        const end = new Date(conflict.overlap_end);
        return `${dayFormat.format(start)}, ${timeFormat.format(start)}–${timeFormat.format(end)}`;
    }

    // --- Список конфліктів ---

    // За САЗ обидва заняття стоять в аудиторії конфлікту, але забронювати її система може лише для одного:
    // друге заняття не має бронювання, доки диспетчер не призначить йому іншу аудиторію.
    function lessonBlock(lesson, conflict) {
        const roomBadge = lesson.room
            ? el('span', { className: 'badge badge-room' }, [
                el('i', { className: 'fa-solid fa-door-open' }), el('span', { text: `${roomLabel(lesson.room)} · заброньовано` }),
            ])
            : el('span', { className: 'badge badge-changed', text: `${roomLabel(conflict.room)} · не заброньовано, зайнято` });
        return el('div', { className: 'conflict-lesson' }, [
            el('div', { className: 'lesson-subject', text: formatSubjectName(lesson.subject), attrs: { title: lesson.subject } }),
            el('div', { className: 'lesson-meta' }, [
                el('span', { text: `${shortTime(lesson.start_time)}–${shortTime(lesson.end_time)}` }),
                el('span', { text: formatGroupName(lesson.group), attrs: { title: lesson.group } }),
                el('span', { text: lesson.teacher || 'Викладача не вказано' }),
                roomBadge,
            ]),
        ]);
    }

    function conflictCard(conflict) {
        const resolved = conflict.status === 'resolved';
        const statusBadge = resolved
            ? el('span', { className: 'badge badge-resolved', text: 'Вирішено' })
            : el('span', { className: 'badge badge-open', text: 'Відкритий' });

        const foot = el('div', { className: 'conflict-foot' }, [
            el('span', {
                text: resolved
                    ? `Вирішено ${dateTimeFormat.format(new Date(conflict.resolved_at))}`
                    : `Виявлено ${dateTimeFormat.format(new Date(conflict.detected_at))}`,
            }),
        ]);
        if (!resolved) {
            const resolveButton = el('button', { className: 'btn btn-primary' }, [
                el('i', { className: 'fa-solid fa-screwdriver-wrench' }), el('span', { text: 'Розв\'язати' }),
            ]);
            resolveButton.addEventListener('click', () => openResolve(conflict));
            foot.append(resolveButton);
        }

        return el('article', { className: `conflict-card${resolved ? ' is-resolved' : ''}` }, [
            el('div', { className: 'conflict-head' }, [
                el('div', { className: 'conflict-when' }, [
                    el('span', { text: overlapLabel(conflict) }),
                    el('span', { className: 'badge badge-room' }, [
                        el('i', { className: 'fa-solid fa-triangle-exclamation' }), el('span', { text: roomLabel(conflict.room) }),
                    ]),
                ]),
                statusBadge,
            ]),
            el('div', { className: 'conflict-lessons' }, [lessonBlock(conflict.first_lesson, conflict), lessonBlock(conflict.second_lesson, conflict)]),
            foot,
        ]);
    }

    async function loadConflicts() {
        hideNotice(pageNotice);
        listBox.replaceChildren(el('div', { className: 'state-message', text: 'Завантаження конфліктів…' }));
        try {
            const result = await UniSpaceApi.get(`conflicts/?status=${encodeURIComponent(statusFilter.value)}&limit=200`);
            if (!result.conflicts.length) {
                const text = statusFilter.value === 'resolved' ? 'Вирішених конфліктів ще немає.' : result.message;
                listBox.replaceChildren(el('div', { className: 'state-message' }, [
                    el('i', { className: 'fa-regular fa-circle-check' }),
                    el('span', { text }),
                ]));
                return;
            }
            listBox.replaceChildren(...result.conflicts.map(conflictCard));
        } catch (error) {
            listBox.replaceChildren();
            showNotice(pageNotice, 'error', `Не вдалося завантажити конфлікти: ${UniSpaceApi.describeError(error)}`);
        }
    }

    // --- Розв'язання ---

    function setModal(open) {
        modal.classList.toggle('active', open);
    }

    function selectable(node, onSelect) {
        node.addEventListener('click', onSelect);
        node.addEventListener('keydown', (keyEvent) => {
            if (keyEvent.key === 'Enter' || keyEvent.key === ' ') {
                keyEvent.preventDefault();
                onSelect();
            }
        });
    }

    function markSelected(container, node) {
        container.querySelectorAll('.room-option').forEach((option) => option.classList.remove('selected'));
        node.classList.add('selected');
    }

    function renderLessonChoice() {
        lessonChoice.replaceChildren();
        [current.first_lesson, current.second_lesson].forEach((lesson) => {
            const option = el('div', { className: 'room-option', attrs: { tabindex: '0', role: 'button' } }, [
                el('div', {}, [
                    el('div', { className: 'room-option-title', text: lessonTitle(lesson) }),
                    el('div', { className: 'room-option-meta' }, [
                        el('span', { text: lesson.teacher || 'Викладача не вказано' }),
                        el('span', {
                            text: lesson.room
                                ? `заброньовано: ${roomLabel(lesson.room)}`
                                : `за САЗ: ${roomLabel(current.room)}, але аудиторію вже зайнято`,
                        }),
                    ]),
                ]),
                el('i', { className: 'fa-regular fa-circle-check' }),
            ]);
            const choose = () => {
                markSelected(lessonChoice, option);
                selectedLesson = lesson;
                void loadAlternatives(false);
            };
            selectable(option, choose);
            lessonChoice.append(option);
            // За замовчуванням переносимо заняття, якому через конфлікт не вдалося забронювати аудиторію
            if (!lesson.room && !selectedLesson) choose();
        });
        if (!selectedLesson) {
            lessonChoice.querySelector('.room-option')?.click();
        }
    }

    function renderRooms(result) {
        roomList.replaceChildren();
        selectedRoomId = null;
        confirmButton.disabled = true;

        if (result.message) {
            showNotice(resolveNotice, 'info', result.message);
        } else {
            hideNotice(resolveNotice);
        }
        expandButton.hidden = result.expanded;

        result.rooms.forEach((room) => {
            const features = [`${room.capacity} місць`];
            if (room.projector_working) features.push('проєктор');
            if (room.has_computers) features.push("комп'ютери");
            const option = el('div', { className: 'room-option', attrs: { tabindex: '0', role: 'button' } }, [
                el('div', {}, [
                    el('div', { className: 'room-option-title', text: roomLabel(room) }),
                    el('div', { className: 'room-option-meta' }, features.map((f) => el('span', { text: f }))),
                ]),
                el('i', { className: 'fa-regular fa-circle-check' }),
            ]);
            selectable(option, () => {
                markSelected(roomList, option);
                selectedRoomId = room.id;
                confirmButton.disabled = false;
            });
            roomList.append(option);
        });
    }

    async function loadAlternatives(expand) {
        const lessonId = selectedLesson.id;
        roomList.replaceChildren(el('div', { className: 'state-message', text: 'Шукаємо вільні аудиторії…' }));
        confirmButton.disabled = true;
        try {
            const query = `lesson_id=${encodeURIComponent(lessonId)}${expand ? '&expand=true' : ''}`;
            const result = await UniSpaceApi.get(`conflicts/${current.id}/alternatives/?${query}`);
            if (selectedLesson?.id === lessonId) renderRooms(result); // поки чекали, могли обрати інше заняття
        } catch (error) {
            roomList.replaceChildren();
            showNotice(resolveNotice, 'error', UniSpaceApi.describeError(error));
        }
    }

    function openResolve(conflict) {
        current = conflict;
        selectedLesson = null;
        selectedRoomId = null;
        reasonInput.value = '';
        hideNotice(resolveNotice);
        roomList.replaceChildren();
        expandButton.hidden = true;
        document.getElementById('resolve-summary').textContent =
            `Аудиторія ${roomLabel(conflict.room)} · ${overlapLabel(conflict)}`;
        setModal(true);
        renderLessonChoice();
    }

    expandButton.addEventListener('click', () => {
        void loadAlternatives(true);
    });
    document.getElementById('btn-resolve-cancel').addEventListener('click', () => setModal(false));

    confirmButton.addEventListener('click', async () => {
        if (!selectedLesson || !selectedRoomId) return;
        confirmButton.disabled = true;
        try {
            await UniSpaceApi.post(`conflicts/${current.id}/resolve/`, {
                json: { lesson_id: selectedLesson.id, room_id: selectedRoomId, reason: reasonInput.value.trim() },
            });
            setModal(false);
            const subject = formatSubjectName(selectedLesson.subject);
            await loadConflicts();
            showNotice(pageNotice, 'success', `Конфлікт розв'язано: «${subject}» перенесено в іншу аудиторію.`);
        } catch (error) {
            showNotice(resolveNotice, 'error', UniSpaceApi.describeError(error));
            confirmButton.disabled = false;
            if (error.status === 409) void loadAlternatives(false); // аудиторію щойно зайняли - оновлюємо список
        }
    });

    statusFilter.addEventListener('change', () => void loadConflicts());
    document.getElementById('btn-refresh').addEventListener('click', () => void loadConflicts());

    void loadConflicts();
});
