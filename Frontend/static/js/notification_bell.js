/*
 * Лічильник непрочитаних сповіщень на дзвіночку у верхній панелі (FR-015, FR-016).
 * Після входу читає unread_count з GET /notifications/?limit=1; сторінка «Сповіщення» оновлює лічильник
 * подією 'unispace:unread' з detail = кількість непрочитаних.
 *
 * Примітка щодо використання ШІ: скрипт згенеровано ШІ (Claude).
 */
(() => {
    function setUnreadCount(count) {
        document.querySelectorAll('.js-unread-count').forEach((badge) => {
            badge.hidden = !count;
            badge.textContent = count > 99 ? '99+' : String(count);
        });
        document.querySelectorAll('.notification-bell').forEach((bell) => {
            bell.setAttribute('aria-label', count ? `Сповіщення: ${count} непрочитаних` : 'Сповіщення');
        });
    }

    document.addEventListener('unispace:unread', (event) => setUnreadCount(event.detail));

    document.addEventListener('unispace:user', async () => {
        try {
            const result = await UniSpaceApi.get('notifications/?limit=1');
            setUnreadCount(result.unread_count);
        } catch (error) {
            // Лічильник не критичний: без нього сторінка працює, сповіщення доступні на своїй сторінці
            console.warn('Не вдалося отримати кількість сповіщень:', error);
        }
    });
})();
