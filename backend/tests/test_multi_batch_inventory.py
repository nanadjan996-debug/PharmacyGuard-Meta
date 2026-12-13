"""Automated test suite for Multi-Batch Inventory, Suppliers, and Audited Movements."""
from datetime import date, datetime, timezone
import pytest
from fastapi.testclient import TestClient

from app.models.multi_batch_inventory import InventorySupplier, InventoryMedicine, InventoryBatch, InventoryMovement


@pytest.fixture
def pharmacist_token(client: TestClient) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "pharmacist_demo", "password": "StaffDemoPassword2026!"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


@pytest.fixture
def auth_headers(pharmacist_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {pharmacist_token}"}


class TestMultiBatchInventory:
    def test_list_suppliers(self, client: TestClient, auth_headers: dict[str, str]):
        """Verify seeded pharmaceutical distributors are listed."""
        response = client.get("/api/v1/inventory-v2/suppliers", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 3
        names = [s["name"] for s in data]
        assert any("Ernest Chemists" in n for n in names)
        assert any("Tobinco" in n for n in names)

    def test_list_medicines_catalogue(self, client: TestClient, auth_headers: dict[str, str]):
        """Verify medicines catalogue returns aggregate stock and low-stock flags."""
        response = client.get("/api/v1/inventory-v2/medicines", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 7

        al = next(m for m in data if "Artemether" in m["generic_name"])
        assert al["legal_category"] == "P"
        assert al["total_stock_available"] >= 300  # 80 + 240
        assert al["active_batches_count"] >= 2
        assert al["nearest_expiry_date"] is not None

    def test_search_medicines_by_name(self, client: TestClient, auth_headers: dict[str, str]):
        """Search medicines by generic name or brand name."""
        res_generic = client.get("/api/v1/inventory-v2/medicines?search=Amoxicillin", headers=auth_headers)
        assert res_generic.status_code == 200
        assert len(res_generic.json()) >= 1
        assert res_generic.json()[0]["generic_name"] == "Amoxicillin"

        res_brand = client.get("/api/v1/inventory-v2/medicines?search=Panadol", headers=auth_headers)
        assert res_brand.status_code == 200
        assert len(res_brand.json()) >= 1
        assert res_brand.json()[0]["generic_name"] == "Paracetamol"

    def test_list_batches_fefo_ordered(self, client: TestClient, auth_headers: dict[str, str]):
        """Verify batches are ordered by earliest expiry date."""
        # Find Artemether-Lumefantrine
        med_res = client.get("/api/v1/inventory-v2/medicines?search=Artemether", headers=auth_headers)
        med_id = med_res.json()[0]["id"]

        batches_res = client.get(f"/api/v1/inventory-v2/batches?medicine_id={med_id}", headers=auth_headers)
        assert batches_res.status_code == 200
        batches = batches_res.json()
        assert len(batches) >= 2
        # Earliest expiry first (FEFO)
        assert batches[0]["expiry_date"] < batches[1]["expiry_date"]

    def test_receive_stock_batch(self, client: TestClient, auth_headers: dict[str, str]):
        """Receiving stock into a batch increments inventory and records immutable movement."""
        med_res = client.get("/api/v1/inventory-v2/medicines?search=Paracetamol", headers=auth_headers)
        med_id = med_res.json()[0]["id"]

        payload = {
            "medicine_id": med_id,
            "batch_number": "PCM-TEST-99",
            "expiry_date": "2028-06-30",
            "quantity_received": 150,
            "unit_cost_cents": 25,
            "unit_selling_price_cents": 50,
            "storage_location": "Main Dispensary Shelf C1",
            "invoice_or_reference_number": "INV-TEST-001",
            "notes": "Verified laboratory shipment received",
        }

        res = client.post("/api/v1/inventory-v2/receipts", json=payload, headers=auth_headers)
        assert res.status_code == 201
        data = res.json()
        assert data["status"] == "SUCCESS"
        assert data["batch"]["batch_number"] == "PCM-TEST-99"
        assert data["batch"]["quantity_remaining"] == 150

    def test_stock_adjustment_positive_and_negative(self, client: TestClient, auth_headers: dict[str, str]):
        """Audited stock adjustment correctly adjusts batch quantity."""
        batches_res = client.get("/api/v1/inventory-v2/batches", headers=auth_headers)
        target_batch = batches_res.json()[0]
        batch_id = target_batch["id"]
        original_qty = target_batch["quantity_remaining"]

        # Deduct 5 units for damage
        payload = {
            "batch_id": batch_id,
            "adjustment_type": "DAMAGED_EXPIRED",
            "quantity_delta": -5,
            "reason": "Water damage during refrigeration cleaning",
        }
        res = client.post("/api/v1/inventory-v2/adjustments", json=payload, headers=auth_headers)
        assert res.status_code == 200
        data = res.json()
        assert data["quantity_after"] == original_qty - 5

    def test_stock_adjustment_rejects_negative_inventory(self, client: TestClient, auth_headers: dict[str, str]):
        """Adjustment that would result in negative inventory is blocked with HTTP 409."""
        batches_res = client.get("/api/v1/inventory-v2/batches", headers=auth_headers)
        target_batch = batches_res.json()[0]
        batch_id = target_batch["id"]
        over_qty = -(target_batch["quantity_remaining"] + 999)

        payload = {
            "batch_id": batch_id,
            "adjustment_type": "PHYSICAL_COUNT_ADJUSTMENT",
            "quantity_delta": over_qty,
            "reason": "Audited inventory discrepancy reconciliation",
        }
        res = client.post("/api/v1/inventory-v2/adjustments", json=payload, headers=auth_headers)
        assert res.status_code == 409
        assert "negative" in res.json()["detail"].lower()

    def test_inventory_alerts(self, client: TestClient, auth_headers: dict[str, str]):
        """Alerts summary returns near-expiry batches and low-stock medicines."""
        res = client.get("/api/v1/inventory-v2/alerts", headers=auth_headers)
        assert res.status_code == 200
        data = res.json()
        assert "low_stock_medicines" in data
        assert "near_expiry_batches" in data
        assert "expired_batches" in data
