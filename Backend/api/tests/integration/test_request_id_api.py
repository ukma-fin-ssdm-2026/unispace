"""
Інтеграційні тести: тіло помилки API містить справжній request_id, що збігається із заголовком X-Request-ID
(USAB-001).

Примітка щодо використання ШІ: тести написано з допомогою ШІ (Claude); запуск pytest виконує автор PR.
"""

import uuid

import pytest
from django.urls import reverse
from rest_framework import status

pytestmark = pytest.mark.django_db

UNKNOWN_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


@pytest.mark.req("USAB-001")
def test_not_found_error_uses_the_same_id_as_response_header(api_client, dispatcher):
    api_client.force_authenticate(user=dispatcher)

    response = api_client.delete(reverse("booking-detail", args=[UNKNOWN_ID]))

    request_id = response.json()["error"]["request_id"]
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert request_id == response["X-Request-ID"]
    assert request_id != "req_abc123"


@pytest.mark.req("USAB-001")
def test_validation_error_echoes_client_request_id(api_client, teacher):
    api_client.force_authenticate(user=teacher)

    response = api_client.post(
        reverse("booking-list-create"),
        {"lesson_id": "not-a-uuid"},
        format="json",
        HTTP_X_REQUEST_ID="client-trace-0001",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["request_id"] == "client-trace-0001"
