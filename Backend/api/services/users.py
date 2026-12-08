"""
Керування ролями користувачів диспетчером (FR-003).

Роль зчитується з бази під час кожного запиту (перевірки прав у views.py), тому після збереження
нова роль діє одразу: окремо скидати сесії чи кеш не потрібно.

Примітка щодо використання ШІ: модуль написано з допомогою ШІ (Claude) за FR-003 і FR-002;
перевірено тестами test_users_api.py і test_user_roles.py. Код верифікувала Тимохина Ксенія.
"""

import logging

logger = logging.getLogger(__name__)


class SelfRoleChangeError(Exception):
    """Диспетчер намагається змінити власну роль."""


def change_user_role(actor, target, new_role):
    """
    Призначає `target` нову роль від імені диспетчера `actor`.

    Власну роль змінювати заборонено: інакше єдиний диспетчер міг би позбавити систему адміністрування.
    Повторне призначення поточної ролі нічого не змінює і помилкою не вважається.
    Повертає True, якщо роль справді змінилась.
    """
    if target.role == new_role:
        return False
    if actor.id == target.id:
        raise SelfRoleChangeError("Диспетчер не може змінити власну роль")

    previous_role = target.role
    target.role = new_role
    target.save(update_fields=["role"])
    logger.info("Користувачу %s змінено роль %s -> %s (диспетчер %s)", target.id, previous_role, new_role, actor.id)
    return True
