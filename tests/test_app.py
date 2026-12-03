import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_home_page(client):
    response = client.get("/")
    assert response.status_code == 200


def test_upload_page(client):
    response = client.get("/upload")
    assert response.status_code == 200


def test_missing_document_returns_404(client):
    response = client.get("/document/999999")
    assert response.status_code == 404
