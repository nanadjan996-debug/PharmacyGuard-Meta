from fastapi.testclient import TestClient


def _chief_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "chief_demo", "password": "ChiefDemoPassword2026!"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_pharmacy_branding_is_public_neutral_and_reveals_no_pharmacy(client: TestClient):
    res = client.get("/api/v1/pharmacy/branding")
    assert res.status_code == 200
    assert res.json() == {"name": "PharmacyGuard"}


def test_chief_updates_only_their_own_pharmacy_profile(client: TestClient):
    headers = _chief_headers(client)
    original = client.get("/api/v1/pharmacy/profile", headers=headers).json()["name"]
    updated = client.put(
        "/api/v1/pharmacy/profile", headers=headers, json={"name": "Community Health Pharmacy"}
    )
    assert updated.status_code == 200
    assert client.get("/api/v1/pharmacy/profile", headers=headers).json()["name"] == "Community Health Pharmacy"
    # Public sign-in branding never exposes pharmacy details.
    assert client.get("/api/v1/pharmacy/branding").json() == {"name": "PharmacyGuard"}
    restored = client.put("/api/v1/pharmacy/profile", headers=headers, json={"name": original})
    assert restored.status_code == 200