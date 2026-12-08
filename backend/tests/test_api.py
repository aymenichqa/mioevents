import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.youtube import extract_video_id


def test_extract_video_id():
    assert extract_video_id("https://youtu.be/abcdefghijk") == "abcdefghijk"
    with pytest.raises(ValueError):
        extract_video_id("https://example.com")


def test_health_and_access_control():
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.post("/imports", json={"url": "x"}).status_code == 401
