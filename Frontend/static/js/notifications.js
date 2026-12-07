/*
 * «Сповіщення» (усі ролі, FR-015, FR-016): GET /notifications/ (сторінками по PAGE_SIZE, фільтр «лише непрочитані»),
 * POST /notifications/{id}/read/ і POST /notifications/read-all/. Лічильник на дзвіночку оновлюється
 * подією 'unispace:unread' (notification_bell.js).
 *
 * Примітка щодо використання ШІ: скрипт згенеровано ШІ (Claude).
 */
document.addEventListener('unispace:user', () => {
    const PAGE_SIZE = 20;
    const TYPES = {
        room_changed: { title: 'Змінено аудиторію', icon: 'fa-solid fa-right-left', className: '' },
        conflict_detected: { title: 'Конфлікт розкладу', icon: 'fa-solid fa-triangle-exclamation', className: 'is-conflict' },
        sync_failed: { title: 'Збій синхронізації із САЗ', icon: 'fa-solid fa-rotate', className: 'is-conflict' },
    };
    const DEFAULT_TYPE = { title: 'Сповіщення', icon: 'fa-regular fa-bell', className: '' };

    const listBox = document.getElementById('notifications');
    const pageNotice = document.getElementById('page-notice');
    const unreadOnlyButton = document.getElementById('btn-unread-only');
    const readAllButton = document.getElementById('btn-read-all');
    const moreButton = document.getElementById('btn-more');

    const dateTimeFormat = new Intl.DateTimeFormat('uk-UA', { dateStyle: 'medium', timeStyle: 'short' });

    let unreadOnly = false;
    let loaded = 0;

    function showNotice(kind, text) {
        pageNotice.hidden = false;
        pageNotice.className = `notice notice-${kind}`;
        pageNotice.textContent = text;
    }

    function setUnreadCount(count) {
        readAllButton.disabled = !count;
        document.dispatchEvent(new CustomEvent('unispace:unread', { detail: count }));
    }

    function emptyState() {
        return el('div', { className: 'state-message' }, [
            el('i', { className: 'fa-regular fa-bell-slash' }),
            el('span', { text: unreadOnly ? 'Непрочитаних сповіщень немає.' : 'Сповіщень поки немає.' }),
        ]);
    }

    function notificationItem(notification) {
        const kind = TYPES[notification.type] || DEFAULT_TYPE;
        const item = el('article', { className: `notification-item${notification.is_read ? '' : ' is-unread'}` }, [
            el('div', { className: `notification-icon ${kind.className}` }, [el('i', { className: kind.icon })]),
            el('div', {}, [
                el('div', { className: 'notification-title', text: kind.title }),
                el('div', { className: 'notification-message', text: notification.message }),
                el('div', { className: 'notification-time', text: dateTimeFormat.format(new Date(notification.created_at)) }),
            ]),
        ]);

        if (!notification.is_read) {
            const readButton = el('button', { className: 'btn btn-outline' }, [
                el('i', { className: 'fa-solid fa-check' }), el('span', { text: 'Прочитано' }),
            ]);
            readButton.addEventListener('click', async () => {
                readButton.disabled = true;
                try {
                    await UniSpaceApi.post(`notifications/${notification.id}/read/`);
                    if (unreadOnly) {
                        item.remove();
                        loaded -= 1;
                        if (!listBox.children.length) listBox.append(emptyState());
                    } else {
                        item.classList.remove('is-unread');
                        readButton.remove();
                    }
                    await refreshUnreadCount();
                } catch (error) {
                    readButton.disabled = false;
                    showNotice('error', UniSpaceApi.describeError(error));
                }
            });
            item.append(readButton);
        }
        return item;
    }

    async function refreshUnreadCount() {
        const result = await UniSpaceApi.get('notifications/?limit=1');
        setUnreadCount(result.unread_count);
    }

    async function loadPage(reset) {
        pageNotice.hidden = true;
        if (reset) {
            loaded = 0;
            listBox.replaceChildren(el('div', { className: 'state-message', text: 'Завантаження сповіщень…' }));
        }
        moreButton.disabled = true;
        try {
            const query = `limit=${PAGE_SIZE}&offset=${loaded}${unreadOnly ? '&unread=true' : ''}`;
            const result = await UniSpaceApi.get(`notifications/?${query}`);
            if (reset) listBox.replaceChildren();
            listBox.append(...result.notifications.map(notificationItem));
            loaded += result.notifications.length;
            if (!loaded) listBox.append(emptyState());
            moreButton.hidden = result.notifications.length < PAGE_SIZE;
            setUnreadCount(result.unread_count);
        } catch (error) {
            if (reset) listBox.replaceChildren();
            showNotice('error', `Не вдалося завантажити сповіщення: ${UniSpaceApi.describeError(error)}`);
        } finally {
            moreButton.disabled = false;
        }
    }

    unreadOnlyButton.addEventListener('click', () => {
        unreadOnly = !unreadOnly;
        unreadOnlyButton.setAttribute('aria-pressed', String(unreadOnly));
        unreadOnlyButton.classList.toggle('btn-primary', unreadOnly);
        unreadOnlyButton.classList.toggle('btn-outline', !unreadOnly);
        void loadPage(true);
    });

    readAllButton.addEventListener('click', async () => {
        readAllButton.disabled = true;
        try {
            const result = await UniSpaceApi.post('notifications/read-all/');
            showNotice('success', `Позначено прочитаними: ${result.updated}.`);
            const notice = pageNotice.textContent;
            await loadPage(true);
            showNotice('success', notice);
        } catch (error) {
            readAllButton.disabled = false;
            showNotice('error', UniSpaceApi.describeError(error));
        }
    });

    moreButton.addEventListener('click', () => void loadPage(false));

    void loadPage(true);
});
