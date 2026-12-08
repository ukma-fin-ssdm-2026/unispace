/*
 * «Користувачі» (диспетчер): GET /api/v1/users/ з пошуком і фільтром за роллю, PATCH /api/v1/users/{id}/ для зміни ролі (FR-003).
 * API повертає простий список без загальної кількості, тому для сторінки запитуємо на 1 запис більше, ніж показуємо.
 * Власну роль змінити не можна (бекенд відповість 409), тож селектор у власному рядку вимкнено.
 * Використовує UniSpaceApi та el() із api.js.
 *
 * Примітка щодо використання ШІ: скрипт згенеровано ШІ (Claude). Код верифікувала Тимохина Ксенія.
 */
document.addEventListener('unispace:user', (event) => {
    const accessNotice = document.getElementById('access-notice');
    const filtersPanel = document.getElementById('users-panel');
    const resultsPanel = document.getElementById('users-results-panel');
    const refreshButton = document.getElementById('btn-refresh');

    if (event.detail?.role !== 'dispatcher') {
        accessNotice.hidden = false;
        accessNotice.className = 'notice notice-error';
        accessNotice.textContent = 'Керування користувачами доступне лише диспетчеру.';
        filtersPanel.hidden = true;
        resultsPanel.hidden = true;
        refreshButton.hidden = true;
        return;
    }

    const currentUserId = event.detail.id;
    const PAGE_SIZE = 20;
    const SEARCH_DELAY_MS = 300;
    const ROLES = [
        { value: 'student', label: 'Студент' },
        { value: 'teacher', label: 'Викладач' },
        { value: 'dispatcher', label: 'Диспетчер' },
    ];

    const searchInput = document.getElementById('filter-search');
    const roleSelect = document.getElementById('filter-role');
    const resetButton = document.getElementById('btn-reset');
    const notice = document.getElementById('users-notice');
    const listBox = document.getElementById('users-list');
    const pager = document.getElementById('users-pager');
    const prevButton = document.getElementById('btn-prev');
    const nextButton = document.getElementById('btn-next');
    const pagerLabel = document.getElementById('pager-label');

    let offset = 0;
    let requestId = 0; // відповідь на застарілий запит ігноруємо, щоб швидкі зміни фільтрів не перемішували сторінки
    let searchTimer = null;

    // --- Сповіщення ---

    function showNotice(kind, text) {
        notice.hidden = false;
        notice.className = `notice notice-${kind}`;
        notice.textContent = text;
    }

    function hideNotice() {
        notice.hidden = true;
        notice.textContent = '';
    }

    // --- Таблиця ---

    function roleLabel(value) {
        return ROLES.find((role) => role.value === value)?.label || value;
    }

    function nameCell(user) {
        const children = [el('span', { text: user.full_name || '—', className: user.full_name ? '' : 'cell-muted' })];
        if (user.id === currentUserId) {
            children.push(el('span', { className: 'badge badge-self', text: 'Це ви' }));
        }
        if (!user.is_active) {
            children.push(el('span', { className: 'badge badge-inactive', text: 'Неактивний' }));
        }
        return el('td', {}, children);
    }

    /** Селектор ролі в рядку: зміна одразу надсилає PATCH; у разі помилки повертаємо попереднє значення. */
    function roleCell(user, row) {
        const select = el('select', {
            className: 'role-select',
            attrs: { 'aria-label': `Роль користувача ${user.email}` },
        }, ROLES.map((role) => {
            const option = el('option', { text: role.label, attrs: { value: role.value } });
            option.selected = role.value === user.role;
            return option;
        }));

        if (user.id === currentUserId) {
            select.disabled = true;
            select.title = 'Власну роль змінити не можна';
        } else {
            select.addEventListener('change', () => void changeRole(user, select, row));
        }
        return el('td', {}, [select]);
    }

    async function changeRole(user, select, row) {
        const previousRole = user.role;
        const newRole = select.value;
        hideNotice();
        select.disabled = true;
        try {
            const updated = await UniSpaceApi.patch(`users/${user.id}/`, { json: { role: newRole } });
            user.role = updated.role;
            select.value = updated.role;
            showNotice('success', `Роль користувача ${user.email} змінено на «${roleLabel(updated.role)}».`);
            row.classList.add('is-saved');
            setTimeout(() => row.classList.remove('is-saved'), 1500);
        } catch (error) {
            select.value = previousRole;
            showNotice('error', `Не вдалося змінити роль: ${UniSpaceApi.describeError(error)}`);
        } finally {
            select.disabled = false;
        }
    }

    function userRow(user) {
        const row = el('tr');
        row.append(
            nameCell(user),
            el('td', { text: user.email }),
            roleCell(user, row),
        );
        return row;
    }

    function renderTable(users) {
        const headers = ['Імʼя', 'Email', 'Роль'];
        listBox.replaceChildren(el('div', { className: 'table-scroll' }, [
            el('table', { className: 'data-table users-table' }, [
                el('thead', {}, [el('tr', {}, headers.map((h) => el('th', { text: h })))]),
                el('tbody', {}, users.map(userRow)),
            ]),
        ]));
    }

    function renderEmpty() {
        listBox.replaceChildren(el('div', { className: 'state-message' }, [
            el('i', { className: 'fa-solid fa-users-gear' }),
            el('span', { text: 'Користувачів за обраними умовами немає.' }),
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
        const search = searchInput.value.trim();
        if (search) params.set('search', search);
        if (roleSelect.value) params.set('role', roleSelect.value);
        return params;
    }

    async function loadUsers() {
        hideNotice();
        const currentRequest = ++requestId;
        listBox.setAttribute('aria-busy', 'true');
        try {
            const users = await UniSpaceApi.get(`users/?${buildQuery()}`);
            if (currentRequest !== requestId) return;

            if (!users.length && offset > 0) {
                // Записів на цій сторінці вже немає (наприклад, змінили фільтр): повертаємося на першу
                offset = 0;
                await loadUsers();
                return;
            }
            const hasNext = users.length > PAGE_SIZE;
            const visible = users.slice(0, PAGE_SIZE);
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
            showNotice('error', `Не вдалося завантажити користувачів: ${UniSpaceApi.describeError(error)}`);
        } finally {
            if (currentRequest === requestId) listBox.removeAttribute('aria-busy');
        }
    }

    function applyFilters() {
        offset = 0;
        void loadUsers();
    }

    // --- Події ---

    searchInput.addEventListener('input', () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(applyFilters, SEARCH_DELAY_MS);
    });

    roleSelect.addEventListener('change', applyFilters);

    resetButton.addEventListener('click', () => {
        clearTimeout(searchTimer);
        searchInput.value = '';
        roleSelect.value = '';
        applyFilters();
    });

    refreshButton.addEventListener('click', () => void loadUsers());

    prevButton.addEventListener('click', () => {
        offset = Math.max(0, offset - PAGE_SIZE);
        void loadUsers();
    });

    nextButton.addEventListener('click', () => {
        offset += PAGE_SIZE;
        void loadUsers();
    });

    void loadUsers();
});
