"""
SEC-003: журнал аудиту append-only на рівні PostgreSQL.

Django вже забороняє зміну й видалення AuditLog (AuditLog.save/delete, AppendOnlyQuerySet), але це не перехоплює
raw SQL, QuerySet._raw_delete() чи прямі запити до таблиці під роллю застосунку. Тригер BEFORE UPDATE OR DELETE
відхиляє такі операції в самій базі; вставка нових записів лишається дозволеною.

TRUNCATE тригер свідомо не блокує: ним Django очищає базу між транзакційними тестами (flush), а вимкнути тригер
чи очистити таблицю може лише власник таблиці або superuser - це контролюється правами ролі в БД (threat-model.md).

Тригер створюється лише на PostgreSQL: локальний запуск без DATABASE_URL використовує SQLite, де plpgsql немає.

Примітка щодо використання ШІ: міграцію згенеровано ШІ (Claude) за issue #389;
перевірено тестами test_audit_log.py і застосуванням/відкатом міграції на PostgreSQL.
"""

from django.db import migrations

FORWARD_SQL = [
    """
    CREATE OR REPLACE FUNCTION api_auditlog_append_only() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'Записи журналу аудиту не можна змінювати чи видаляти (SEC-003): % на api_auditlog', TG_OP;
    END;
    $$ LANGUAGE plpgsql
    """,
    """
    CREATE TRIGGER api_auditlog_append_only
    BEFORE UPDATE OR DELETE ON api_auditlog
    FOR EACH ROW EXECUTE FUNCTION api_auditlog_append_only()
    """,
]

REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS api_auditlog_append_only ON api_auditlog",
    "DROP FUNCTION IF EXISTS api_auditlog_append_only()",
]


def _postgresql_only(statements):
    def run(apps, schema_editor):
        if schema_editor.connection.vendor != "postgresql":
            return
        for statement in statements:
            schema_editor.execute(statement, params=None)

    return run


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0004_studentdiscipline"),
    ]

    operations = [
        migrations.RunPython(_postgresql_only(FORWARD_SQL), _postgresql_only(REVERSE_SQL)),
    ]
