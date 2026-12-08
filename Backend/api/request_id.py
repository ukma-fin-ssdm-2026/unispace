"""
Ідентифікатор запиту для відповідей із помилками та діагностики (USAB-001).

Middleware бере X-Request-ID від клієнта (якщо він має безпечний формат) або генерує власний, зберігає його
на час запиту й повертає в заголовку відповіді. Той самий ідентифікатор потрапляє в тіло помилки API.

Примітка щодо використання ШІ: модуль написано з допомогою ШІ (Claude); поведінку перевіряють
test_request_id.py та test_request_id_api.py.
"""

import re
import uuid
from contextvars import ContextVar

REQUEST_ID_HEADER = "X-Request-ID"

# Приймаємо лише короткі «безпечні» значення, щоб не пускати в заголовки й логи довільний текст.
_SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{8,64}")

_current_request_id = ContextVar("request_id", default=None)


def new_request_id():
    return f"req_{uuid.uuid4().hex[:12]}"


def get_request_id():
    """ID поточного запиту; поза запитом (юніт-тести, команди) повертає новий ідентифікатор."""
    return _current_request_id.get() or new_request_id()


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _SAFE_REQUEST_ID.fullmatch(incoming) else new_request_id()

        token = _current_request_id.set(request_id)
        try:
            response = self.get_response(request)
        finally:
            _current_request_id.reset(token)

        response[REQUEST_ID_HEADER] = request_id
        return response
