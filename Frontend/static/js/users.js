/*
 * «Користувачі» (диспетчер): GET /api/v1/users/ з пошуком і фільтром за роллю, PATCH /api/v1/users/{id}/ для зміни ролі (FR-003).
 * API повертає простий список без загальної кількості, тому для сторінки запитуємо на 1 запис більше, ніж показуємо.
 * Власну роль змінити не можна (бекенд відповість 409), тож селектор у власному рядку вимкнено.
 * Використовує UniSpaceApi та el() із api.js.
 *
 * Примітка щодо використання ШІ: скрипт згенеровано ШІ (Claude) та доопрацьовано (Gemini). Код верифікувала Тимохина Ксенія.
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
    const SAZ_EMAIL_SUFFIX = '@saz.invalid';
    const ROLES = [
        { value: 'student', label: 'Студент' },
        { value: 'teacher', label: 'Викладач' },
        { value: 'dispatcher', label: 'Диспетчер' },
    ];
    const FILTER_ROLE_OPTIONS = [{ value: '', label: 'Усі ролі' }, ...ROLES];

    const searchInput = document.getElementById('filter-search');
    const roleFilterMount = document.getElementById('filter-role-mount');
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
    let closeActiveSelect = null;

    // --- Кастомний випадаючий список ---
    document.addEventListener('click', (clickEvent) => {
        if (closeActiveSelect && !clickEvent.target.closest('.custom-select')) {
            closeActiveSelect();
        }
    });

    document.addEventListener('keydown', (keyEvent) => {
        if (keyEvent.key === 'Escape' && closeActiveSelect) {
            closeActiveSelect(true);
        }
    });

    window.addEventListener('resize', () => {
        if (closeActiveSelect) closeActiveSelect();
    });

    window.addEventListener('scroll', (scrollEvent) => {
        if (closeActiveSelect && !scrollEvent.target?.closest?.('.custom-select__menu')) {
            closeActiveSelect();
        }
    }, true);

    function createCustomSelect({
        options,
        value = '',
        triggerId = '',
        ariaLabel = '',
        compact = false,
        disabled = false,
        title = '',
        onChange = null,
    }) {
        let currentValue = value;
        let isOpen = false;

        const labelSpan = el('span');
        const arrowIcon = el('i', { className: 'fa-solid fa-chevron-down custom-select__arrow' });
        const triggerAttrs = {
            type: 'button',
            'aria-haspopup': 'listbox',
            'aria-expanded': 'false',
        };
        if (triggerId) triggerAttrs.id = triggerId;
        if (ariaLabel) triggerAttrs['aria-label'] = ariaLabel;
        if (title) triggerAttrs.title = title;

        const trigger = el('button', {
            className: 'custom-select__trigger',
            attrs: triggerAttrs,
        }, [labelSpan, arrowIcon]);
        trigger.disabled = disabled;

        const optionElements = options.map((option) => {
            const item = el('li', {
                className: 'custom-select__option',
                text: option.label,
                attrs: {
                    role: 'option',
                    tabindex: '-1',
                    'data-value': option.value,
                    'aria-selected': 'false',
                },
            });
            item.addEventListener('click', () => {
                const previousValue = currentValue;
                setValue(option.value);
                close(true);
                if (option.value !== previousValue && onChange) {
                    onChange(option.value, previousValue);
                }
            });
            return item;
        });

        const menu = el('ul', {
            className: 'custom-select__menu',
            attrs: { role: 'listbox' },
        }, optionElements);

        const wrapper = el('div', {
            className: compact ? 'custom-select custom-select--compact' : 'custom-select',
        }, [trigger, menu]);

        function setValue(nextValue) {
            currentValue = nextValue;
            const matched = options.find((option) => option.value === nextValue) || options[0];
            labelSpan.textContent = matched ? matched.label : nextValue;
            optionElements.forEach((item) => {
                const selected = item.dataset.value === currentValue;
                item.classList.toggle('is-selected', selected);
                item.setAttribute('aria-selected', String(selected));
            });
        }

        function positionMenu() {
            const rect = trigger.getBoundingClientRect();
            const menuHeight = menu.offsetHeight || 160;
            const spaceBelow = window.innerHeight - rect.bottom;
            const openUpward = spaceBelow < menuHeight + 12 && rect.top > menuHeight + 12;

            wrapper.classList.toggle('is-upward', openUpward);
            menu.style.width = `${rect.width}px`;
            menu.style.left = `${rect.left}px`;
            menu.style.top = openUpward
                ? `${Math.max(8, rect.top - menuHeight - 6)}px`
                : `${rect.bottom + 6}px`;
        }

        function close(restoreFocus = false) {
            if (!isOpen) return;
            isOpen = false;
            wrapper.classList.remove('is-open', 'is-upward');
            trigger.setAttribute('aria-expanded', 'false');
            if (closeActiveSelect === close) closeActiveSelect = null;
            if (restoreFocus) trigger.focus();
        }

        function open() {
            if (trigger.disabled) return;
            if (closeActiveSelect && closeActiveSelect !== close) {
                closeActiveSelect();
            }
            positionMenu();
            isOpen = true;
            wrapper.classList.add('is-open');
            trigger.setAttribute('aria-expanded', 'true');
            closeActiveSelect = close;
        }

        trigger.addEventListener('click', (clickEvent) => {
            clickEvent.stopPropagation();
            if (isOpen) {
                close();
            } else {
                open();
            }
        });

        setValue(currentValue);

        return {
            element: wrapper,
            getValue: () => currentValue,
            setValue,
            setDisabled: (nextDisabled) => {
                trigger.disabled = nextDisabled;
                if (nextDisabled) close();
            },
        };
    }

    const roleFilter = createCustomSelect({
        options: FILTER_ROLE_OPTIONS,
        value: '',
        triggerId: 'filter-role',
        onChange: () => applyFilters(),
    });
    roleFilterMount.replaceChildren(roleFilter.element);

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

    // --- Допоміжні функції для користувачів ---
    function roleLabel(value) {
        return ROLES.find((role) => role.value === value)?.label || value;
    }

    function isSazPlaceholderUser(user) {
        return typeof user.email === 'string' && user.email.toLowerCase().endsWith(SAZ_EMAIL_SUFFIX);
    }

    function displayUserIdentifier(user) {
        if (isSazPlaceholderUser(user)) {
            return user.full_name || user.email;
        }
        return user.email;
    }

    // --- Таблиця ---
    function nameCell(user) {
        const children = [el('span', { text: user.full_name || '—', className: user.full_name ? '' : 'cell-muted' })];
        if (user.id === currentUserId) {
            children.push(el('span', { className: 'badge badge-self', text: 'Це ви' }));
        }
        if (isSazPlaceholderUser(user)) {
            children.push(el('span', {
                className: 'badge badge-saz',
                text: 'САЗ',
                attrs: { title: 'Обліковий запис створено автоматично під час імпорту розкладу із САЗ' },
            }));
        }
        if (!user.is_active) {
            children.push(el('span', { className: 'badge badge-inactive', text: 'Неактивний' }));
        }
        return el('td', {}, children);
    }

    function emailCell(user) {
        if (isSazPlaceholderUser(user)) {
            return el('td', {}, [
                el('span', {
                    className: 'cell-muted',
                    text: 'Імпортовано із САЗ (пошту не привʼязано)',
                    attrs: { title: user.email },
                }),
            ]);
        }
        return el('td', { text: user.email });
    }

    /** Селектор ролі в рядку: зміна одразу надсилає PATCH; у разі помилки повертаємо попереднє значення. */
    function roleCell(user, row) {
        const isCurrentUser = user.id === currentUserId;
        const roleSelect = createCustomSelect({
            options: ROLES,
            value: user.role,
            ariaLabel: `Роль користувача ${displayUserIdentifier(user)}`,
            compact: true,
            disabled: isCurrentUser,
            title: isCurrentUser ? 'Власну роль змінити не можна' : '',
            onChange: (newRole) => {
                void changeRole(user, roleSelect, newRole, row);
            },
        });
        return el('td', {}, [roleSelect.element]);
    }

    async function changeRole(user, roleSelect, newRole, row) {
        const previousRole = user.role;
        hideNotice();
        roleSelect.setDisabled(true);
        try {
            const updated = await UniSpaceApi.patch(`users/${user.id}/`, { json: { role: newRole } });
            user.role = updated.role;
            roleSelect.setValue(updated.role);
            showNotice('success', `Роль користувача ${displayUserIdentifier(user)} змінено на «${roleLabel(updated.role)}».`);
            row.classList.add('is-saved');
            setTimeout(() => row.classList.remove('is-saved'), 1500);
        } catch (error) {
            roleSelect.setValue(previousRole);
            showNotice('error', `Не вдалося змінити роль: ${UniSpaceApi.describeError(error)}`);
        } finally {
            roleSelect.setDisabled(false);
        }
    }

    function userRow(user) {
        const row = el('tr');
        row.append(
            nameCell(user),
            emailCell(user),
            roleCell(user, row),
        );
        return row;
    }

    function renderTable(users) {
        const headers = ['Імʼя', 'Email', 'Роль'];
        listBox.replaceChildren(el('div', { className: 'table-scroll' }, [
            el('table', { className: 'data-table users-table' }, [
                el('thead', {}, [el('tr', {}, headers.map((headerText) => el('th', { text: headerText })))]),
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
        const selectedRole = roleFilter.getValue();
        if (selectedRole) params.set('role', selectedRole);
        return params;
    }

    async function loadUsers() {
        if (closeActiveSelect) closeActiveSelect();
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

    resetButton.addEventListener('click', () => {
        clearTimeout(searchTimer);
        searchInput.value = '';
        roleFilter.setValue('');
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
