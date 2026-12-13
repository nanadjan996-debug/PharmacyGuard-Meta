from fastapi.testclient import TestClient


def _chief_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "chief_demo", "password": "ChiefDemoPassword2026!"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_pharmacy_branding_is_public_minimal_and_tracks_profile_changes(client: TestClient):
    initial = client.get("/api/v1/pharmacy/branding")
    assert initial.status_code == 200
    assert set(initial.json()) == {"name"}
    original_name = initial.json()["name"]

    updated = client.put(
        "/api/v1/pharmacy/profile",
        headers=_chief_headers(client),
        json={"name": "Community Health Pharmacy"},
    )
    assert updated.status_code == 200

    branding = client.get("/api/v1/pharmacy/branding")
    assert branding.status_code == 200
    assert branding.json() == {"name": "Community Health Pharmacy"}

    restored = client.put(
        "/api/v1/pharmacy/profile",
        headers=_chief_headers(client),
        json={"name": original_name},
    )
    assert restored.status_code == 200
