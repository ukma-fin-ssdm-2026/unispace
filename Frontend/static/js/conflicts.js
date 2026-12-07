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
    const statusSelect = document.getElementById('status-filter-select');
    const statusTrigger = document.getElementById('status-filter-trigger');
    const statusLabel = statusSelect.querySelector('.custom-select__label');
    const statusOptions = statusSelect.querySelectorAll('.custom-select__option');

    function closeStatusSelect() {
        statusSelect.classList.remove('is-open');
        statusTrigger.setAttribute('aria-expanded', 'false');
    }

    function setStatusFilter(value) {
        statusFilter.value = value;
        const matched = [...statusOptions].find((opt) => opt.dataset.value === value) || statusOptions[0];
        statusLabel.textContent = matched.textContent;
        statusOptions.forEach((opt) => opt.classList.toggle('is-selected', opt === matched));
    }

    statusTrigger.addEventListener('click', (event) => {
        event.stopPropagation();
        const isOpen = statusSelect.classList.toggle('is-open');
        statusTrigger.setAttribute('aria-expanded', String(isOpen));
    });

    statusOptions.forEach((option) => {
        option.addEventListener('click', () => {
            if (statusFilter.value !== option.dataset.value) {
                setStatusFilter(option.dataset.value);
                void loadConflicts();
            }
            closeStatusSelect();
        });
    });

    document.addEventListener('click', (event) => {
        if (!statusSelect.contains(event.target)) closeStatusSelect();
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') closeStatusSelect();
    });

    document.getElementById('btn-refresh').addEventListener('click', () => void loadConflicts());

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

    /**
     * Картка вибору (заняття чи аудиторії) у списку container: клік або Enter/пробіл виділяє її й викликає onSelect.
     * Спільна для обох кроків вікна розв'язання, щоб розмітка й поведінка вибору були в одному місці.
     */
    function optionCard(container, title, metaTexts, onSelect) {
        const card = el('div', { className: 'room-option', attrs: { tabindex: '0', role: 'button' } }, [
            el('div', {}, [
                el('div', { className: 'room-option-title', text: title }),
                el('div', { className: 'room-option-meta' }, metaTexts.map((text) => el('span', { text }))),
            ]),
            el('i', { className: 'fa-regular fa-circle-check' }),
        ]);
        const choose = () => {
            container.querySelectorAll('.room-option').forEach((other) => other.classList.remove('selected'));
            card.classList.add('selected');
            onSelect();
        };
        card.addEventListener('click', choose);
        card.addEventListener('keydown', (keyEvent) => {
            if (keyEvent.key === 'Enter' || keyEvent.key === ' ') {
                keyEvent.preventDefault();
                choose();
            }
        });
        container.append(card);
        return choose;
    }

    function lessonRoomNote(lesson) {
        return lesson.room
            ? `заброньовано: ${roomLabel(lesson.room)}`
            : `за САЗ: ${roomLabel(current.room)}, але аудиторію вже зайнято`;
    }

    function roomFeatures(room) {
        return [
            `${room.capacity} місць`,
            room.projector_working ? 'проєктор' : null,
            room.has_computers ? "комп'ютери" : null,
        ].filter(Boolean);
    }

    function renderLessonChoice() {
        lessonChoice.replaceChildren();
        const choosers = [current.first_lesson, current.second_lesson].map((lesson) => ({
            lesson,
            choose: optionCard(
                lessonChoice,
                lessonTitle(lesson),
                [lesson.teacher || 'Викладача не вказано', lessonRoomNote(lesson)],
                () => {
                    selectedLesson = lesson;
                    void loadAlternatives(false);
                },
            ),
        }));
        // За замовчуванням переносимо заняття, якому через конфлікт не вдалося забронювати аудиторію
        const preferred = choosers.find(({ lesson }) => !lesson.room) || choosers[0];
        preferred.choose();
    }

    function renderRooms(result) {
        roomList.replaceChildren();
        selectedRoomId = null;
        confirmButton.disabled = true;
        expandButton.hidden = result.expanded;
        if (result.message) showNotice(resolveNotice, 'info', result.message);
        else hideNotice(resolveNotice);

        result.rooms.forEach((room) => optionCard(roomList, roomLabel(room), roomFeatures(room), () => {
            selectedRoomId = room.id;
            confirmButton.disabled = false;
        }));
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

    void loadConflicts();
});
