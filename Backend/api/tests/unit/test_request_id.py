"""
Модульні тести RequestIdMiddleware (USAB-001): генерація, прийняття безпечного X-Request-ID,
відхилення небезпечного, відсутність «витоку» ідентифікатора між запитами.

Примітка щодо використання ШІ: тести написано з допомогою ШІ (Claude); запуск pytest виконує автор PR.
"""

import re

import pytest
from django.http import HttpResponse
from django.test import RequestFactory

from api.request_id import REQUEST_ID_HEADER, RequestIdMiddleware, _current_request_id, get_request_id

pytestmark = pytest.mark.req("USAB-001")

GENERATED = re.compile(r"req_[0-9a-f]{12}")
factory = RequestFactory()


def call(request):
    """Виконує запит через middleware; повертає відповідь і ID, який бачив код усередині запиту."""
    seen = {}

    def get_response(_request):
        seen["during"] = get_request_id()
        return HttpResponse("ok")

    return RequestIdMiddleware(get_response)(request), seen["during"]


def test_generates_id_and_returns_it_in_header():
    response, during = call(factory.get("/"))

    assert GENERATED.fullmatch(response[REQUEST_ID_HEADER])
    assert during == response[REQUEST_ID_HEADER]


def test_keeps_safe_client_id():
    response, during = call(factory.get("/", HTTP_X_REQUEST_ID="client-trace-0001"))

    assert response[REQUEST_ID_HEADER] == "client-trace-0001"
    assert during == "client-trace-0001"


@pytest.mark.parametrize(
    "unsafe",
    ["short", "has space inside 123", "x" * 65, "inject\nHeader: 1", "<script>alert(1)</script>"],
)
def test_replaces_unsafe_client_id(unsafe):
    response, _ = call(factory.get("/", HTTP_X_REQUEST_ID=unsafe))

    assert GENERATED.fullmatch(response[REQUEST_ID_HEADER])


def test_each_request_gets_its_own_id_and_context_is_cleared():
    first, _ = call(factory.get("/"))
    second, _ = call(factory.get("/"))

    assert first[REQUEST_ID_HEADER] != second[REQUEST_ID_HEADER]
    assert _current_request_id.get() is None


def test_outside_request_returns_fresh_id():
    first = get_request_id()
    second = get_request_id()

    assert GENERATED.fullmatch(first)
    assert GENERATED.fullmatch(second)
    assert first != second
