function initModal(modalId, triggerSelector, closeBtnId) {
    const modal = document.getElementById(modalId);
    if (!modal) return;

    const setOpen = (show) => modal.classList.toggle('active', show);

    document.querySelectorAll(triggerSelector).forEach((btn) => {
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            setOpen(true);
        });
    });

    const closeBtn = document.getElementById(closeBtnId);
    if (closeBtn) {
        closeBtn.addEventListener('click', () => setOpen(false));
    }

    modal.addEventListener('click', (e) => {
        if (e.target === modal) setOpen(false);
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && modal.classList.contains('active')) {
            setOpen(false);
        }
    });
}

document.addEventListener('DOMContentLoaded', async function () {
    const isLoginPage = window.location.pathname.includes('/login/');

    // 1. ЗАХИСТ СТОРІНОК ТА ОДЕРЖАННЯ ПРОФІЛЮ З БЕКЕНДУ
    if (!isLoginPage) {
        try {
            const userData = await UniSpaceApi.get('auth/me/');

            const userNameElement = document.querySelector('.js-user-name');
            if (userNameElement) {
                userNameElement.textContent = userData.full_name || userData.email;
            }

            // Відображення пунктів меню відповідно до ролі
            document.querySelectorAll('[data-roles]').forEach((item) => {
                if (userData.role) {
                    item.hidden = !item.dataset.roles.split(' ').includes(userData.role);
                }
            });

            // Повідомляємо інші скрипти про завантаження користувача
            document.dispatchEvent(new CustomEvent('unispace:user', { detail: userData }));
        } catch (error) {
            // 403 або помилка мережі — на сторінку входу
            console.error('Не вдалося перевірити авторизацію:', error);
            window.location.href = '/login/';
            return;
        }
    }

    // 2. ЗГОРТАННЯ САЙДБАРУ
    const sidebarToggleBtn = document.getElementById('sidebar-toggle');
    const sidebar = document.getElementById('sidebar');

    if (sidebarToggleBtn && sidebar) {
        sidebarToggleBtn.addEventListener('click', () => {
            const isCollapsed = sidebar.classList.toggle('collapsed');
            const icon = sidebarToggleBtn.querySelector('i');
            if (icon) {
                icon.classList.toggle('fa-chevron-right', isCollapsed);
                icon.classList.toggle('fa-chevron-left', !isCollapsed);
            }
        });
    }

    // 3. МОДАЛЬНІ ВІКНА (ВИХІД ТА ПІДТРИМКА)
    initModal('global-logout-modal', '.js-logout-trigger', 'btn-global-cancel');
    initModal('global-support-modal', '.js-support-trigger', 'btn-support-close');

    const btnConfirm = document.getElementById('btn-global-confirm');
    if (btnConfirm) {
        btnConfirm.addEventListener('click', async () => {
            try {
                await UniSpaceApi.logout();
            } catch (error) {
                console.error('Помилка при виході:', error);
            }
            window.location.href = '/login/';
        });
    }
});
