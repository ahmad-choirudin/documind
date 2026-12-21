import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user(db):
    return User.objects.create_user(email="ana@example.com", password=PASSWORD)


def test_health(client):
    res = client.get("/api/health/")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


@pytest.mark.django_db
def test_register_success_and_no_password_leak(client):
    res = client.post("/api/auth/register/", {"email": "New@Example.com", "password": PASSWORD}, format="json")
    assert res.status_code == 201
    assert res.json()["email"] == "new@example.com"
    assert "password" not in res.json()


@pytest.mark.django_db
def test_register_rejects_weak_password(client):
    res = client.post("/api/auth/register/", {"email": "a@example.com", "password": "12345"}, format="json")
    assert res.status_code == 400


def test_register_rejects_duplicate_email(client, user):
    res = client.post("/api/auth/register/", {"email": "ANA@example.com", "password": PASSWORD}, format="json")
    assert res.status_code == 400


def test_login_and_me(client, user):
    res = client.post("/api/auth/login/", {"email": user.email, "password": PASSWORD}, format="json")
    assert res.status_code == 200
    token = res.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    me = client.get("/api/auth/me/")
    assert me.status_code == 200
    assert me.json()["email"] == user.email


def test_login_wrong_password(client, user):
    res = client.post("/api/auth/login/", {"email": user.email, "password": "wrong"}, format="json")
    assert res.status_code == 401


def test_me_requires_auth(client):
    assert client.get("/api/auth/me/").status_code == 401


def test_change_password(client, user):
    client.force_authenticate(user)
    res = client.post("/api/auth/change-password/",
                      {"old_password": PASSWORD, "new_password": "An0ther-Str0ng-Pass!"}, format="json")
    assert res.status_code == 204
    user.refresh_from_db()
    assert user.check_password("An0ther-Str0ng-Pass!")
