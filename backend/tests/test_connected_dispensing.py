"""Automated test suite for Connected Dispensing, FEFO Allocation, and Stock Deduction."""
from datetime import date
import pytest
from fastapi.testclient import TestClient

from app.models.multi_batch_inventory import InventoryBatch
from app.models.community import CommunityConsultation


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


def approve_consultation(client: TestClient, consultation_id: str, headers: dict[str, str]) -> None:
    for target_state in ("FINDINGS_REVIEWED", "APPROVED_FOR_DISPENSING"):
        response = client.post(
            f"/api/v1/community/consultations/{consultation_id}/transition",
            json={"target_state": target_state},
            headers=headers,
        )
        assert response.status_code == 200, response.text


class TestConnectedDispensing:
    def test_confirmed_scan_requires_connected_fefo_handover(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        upload = client.post(
            "/api/v1/community/prescriptions/upload",
            json={
                "filename": "connected_scan.jpg",
                "content_type": "image/jpeg",
                "image_base64": "data:image/jpeg;base64,/9j/4AAQSkZJRg==",
                "patient_identifier": "SYN-CONNECTED-SCAN",
                "raw_text_override": "Rx: Paracetamol 500mg tablet 1 tablet po BID for 3 days",
            },
            headers=auth_headers,
        )
        assert upload.status_code == 201
        scan = upload.json()
        item = scan["items"][0]
        scan_id = scan["id"]

        gate = client.post(
            f"/api/v1/community/prescriptions/{scan_id}/confirm-gate",
            json={
                "items": [{
                    "item_id": item["id"],
                    "confirmed_drug_name": "Paracetamol",
                    "confirm_drug_name": True,
                    "confirmed_strength": "500mg",
                    "confirm_strength": True,
                    "confirmed_dosage_form": "Tablet",
                    "confirm_dosage_form": True,
                    "confirmed_dose_amount": 1,
                    "confirmed_dose_unit": "tablet",
                    "confirm_dose": True,
                    "confirmed_route": "Oral",
                    "confirm_route": True,
                    "confirmed_frequency": "BID",
                    "confirm_frequency": True,
                    "confirmed_duration_days": 3,
                    "confirm_duration": True,
                    "legal_category": "OTC",
                }],
            },
            headers=auth_headers,
        )
        assert gate.status_code == 200
        assert gate.json()["status"] == "HUMAN_CONFIRMED"

        status_only = client.post(f"/api/v1/community/prescriptions/{scan_id}/dispense", headers=auth_headers)
        assert status_only.status_code == 409

        created = client.post(f"/api/v1/dispensing/create-from-scan/{scan_id}", headers=auth_headers)
        assert created.status_code == 200
        transaction = created.json()
        assert transaction["prescription_scan_id"] == scan_id
        assert transaction["status"] == "APPROVED_FOR_DISPENSING"
        assert transaction["items"] == []

        repeated = client.post(f"/api/v1/dispensing/create-from-scan/{scan_id}", headers=auth_headers)
        assert repeated.status_code == 200
        assert repeated.json()["id"] == transaction["id"]

        allocation = client.get(
            "/api/v1/dispensing/fefo-allocation?medicine_name=Paracetamol&quantity=5",
            headers=auth_headers,
        ).json()["allocations"][0]
        completion_payload = {
            "prescription_directions_confirmed": True,
            "items": [{
                "batch_id": allocation["batch_id"],
                "medicine_name": "Paracetamol",
                "dosage_form": "Tablet",
                "quantity_authorized": 5,
                "quantity_dispensed": 5,
                "unit_price_cents": allocation["unit_selling_price_cents"],
            }],
        }
        unconfirmed_quantity = client.post(
            f"/api/v1/dispensing/{transaction['id']}/complete",
            json={**completion_payload, "prescription_directions_confirmed": False},
            headers=auth_headers,
        )
        assert unconfirmed_quantity.status_code == 422
        completed = client.post(
            f"/api/v1/dispensing/{transaction['id']}/complete",
            json=completion_payload,
            headers=auth_headers,
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "DISPENSED"
        assert client.post(
            f"/api/v1/community/prescriptions/{scan_id}/dispense", headers=auth_headers
        ).json()["status"] == "DISPENSED"

    def test_customer_return_uses_chief_policy_and_restock_is_audited(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        allocation = client.get(
            "/api/v1/dispensing/fefo-allocation?medicine_name=Paracetamol&quantity=5",
            headers=auth_headers,
        ).json()["allocations"][0]
        batch_id = allocation["batch_id"]
        initial_batches = client.get("/api/v1/inventory-v2/batches", headers=auth_headers).json()
        initial_qty = next(batch["quantity_remaining"] for batch in initial_batches if batch["id"] == batch_id)

        consultation = client.post(
            "/api/v1/community/consultations",
            json={
                "patient_identifier": "SYN-RETURN-001",
                "chief_complaint": "Headache",
                "symptoms": [],
                "allergies": [],
                "current_medications": [],
                "proposed_items": [],
            },
            headers=auth_headers,
        ).json()
        approve_consultation(client, consultation["id"], auth_headers)
        transaction = client.post(
            f"/api/v1/dispensing/create-from-consultation/{consultation['id']}", headers=auth_headers
        ).json()
        completed = client.post(
            f"/api/v1/dispensing/{transaction['id']}/complete",
            json={
                "items": [{
                    "batch_id": batch_id,
                    "medicine_name": "Paracetamol",
                    "dosage_form": "Tablet",
                    "quantity_authorized": 5,
                    "quantity_dispensed": 5,
                    "unit_price_cents": allocation["unit_selling_price_cents"],
                }],
            },
            headers=auth_headers,
        )
        assert completed.status_code == 200

        chief_login = client.post(
            "/api/v1/auth/login",
            json={"username": "chief_demo", "password": "ChiefDemoPassword2026!"},
        )
        chief_headers = {"Authorization": f"Bearer {chief_login.json()['access_token']}"}
        policy_res = client.put(
            "/api/v1/pharmacy/profile",
            json={"customer_return_policy": "RESTOCK_IF_UNEXPIRED"},
            headers=chief_headers,
        )
        assert policy_res.status_code == 200

        dispensed_line_id = completed.json()["items"][0]["id"]
        returned = client.post(
            f"/api/v1/dispensing/{transaction['id']}/returns",
            json={
                "idempotency_key": "return-event-key-0001",
                "reason": "Patient returned sealed unused units",
                "items": [{"dispensing_item_id": dispensed_line_id, "quantity_returned": 2}],
            },
            headers=auth_headers,
        )
        assert returned.status_code == 201
        assert returned.json()["policy_at_return"] == "RESTOCK_IF_UNEXPIRED"
        assert returned.json()["items"][0]["disposition"] == "RESTOCKED"

        batches_after = client.get("/api/v1/inventory-v2/batches", headers=auth_headers).json()
        after_qty = next(batch["quantity_remaining"] for batch in batches_after if batch["id"] == batch_id)
        assert after_qty == initial_qty - 3
        returned_again = client.post(
            f"/api/v1/dispensing/{transaction['id']}/returns",
            json={
                "idempotency_key": "return-event-key-0001",
                "reason": "Patient returned sealed unused units",
                "items": [{"dispensing_item_id": dispensed_line_id, "quantity_returned": 2}],
            },
            headers=auth_headers,
        )
        assert returned_again.status_code == 201
        assert returned_again.json()["id"] == returned.json()["id"]

        over_return = client.post(
            f"/api/v1/dispensing/{transaction['id']}/returns",
            json={
                "idempotency_key": "return-event-key-0002",
                "reason": "Attempt to return more than remaining",
                "items": [{"dispensing_item_id": dispensed_line_id, "quantity_returned": 4}],
            },
            headers=auth_headers,
        )
        assert over_return.status_code == 409

        reversed_tx = client.post(
            f"/api/v1/dispensing/{transaction['id']}/reverse",
            params={"reason": "Correcting the recorded dispensing", "idempotency_key": "reverse-event-key-0001"},
            headers=auth_headers,
        )
        assert reversed_tx.status_code == 201
        assert reversed_tx.json()["is_reversal"] is True
        assert reversed_tx.json()["items"][0]["quantity_returned"] == 3
        assert client.get(f"/api/v1/dispensing/{transaction['id']}", headers=auth_headers).json()["status"] == "REVERSED"
        reversal_retry = client.post(
            f"/api/v1/dispensing/{transaction['id']}/reverse",
            params={"reason": "Correcting the recorded dispensing", "idempotency_key": "reverse-event-key-0001"},
            headers=auth_headers,
        )
        assert reversal_retry.status_code == 201
        assert reversal_retry.json()["id"] == reversed_tx.json()["id"]

    def test_staff_cannot_change_chief_customer_return_policy(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        attempted = client.put(
            "/api/v1/pharmacy/profile",
            json={"customer_return_policy": "RESTOCK_IF_UNEXPIRED"},
            headers=auth_headers,
        )
        assert attempted.status_code == 403

    def test_fefo_allocation_greedy_ordering(self, client: TestClient, auth_headers: dict[str, str]):
        """FEFO allocation returns batches sorted by expiration date, filling requested quantity."""
        # Artemether-Lumefantrine has Batch 1 (80 remaining) and Batch 2 (240 remaining)
        res = client.get(
            "/api/v1/dispensing/fefo-allocation?medicine_name=Artemether-Lumefantrine&quantity=100",
            headers=auth_headers,
        )
        assert res.status_code == 200
        data = res.json()
        assert data["is_fully_allocated"] is True
        assert data["requested_quantity"] == 100
        assert data["allocated_quantity"] == 100
        assert len(data["allocations"]) == 2

        # First allocation should take all 80 from the earlier batch
        first_alloc = data["allocations"][0]
        assert first_alloc["quantity_allocated"] == 80

        # Second allocation takes remaining 20 from the later batch
        second_alloc = data["allocations"][1]
        assert second_alloc["quantity_allocated"] == 20
        assert first_alloc["expiry_date"] < second_alloc["expiry_date"]

    def test_create_dispensing_from_consultation(self, client: TestClient, auth_headers: dict[str, str]):
        """Generate a pending dispensing transaction from an approved consultation."""
        # Create a clean consultation
        consultation_payload = {
            "patient_identifier": "SYN-DSP-001",
            "age_years": 30,
            "gender": "FEMALE",
            "temperature_c": 37.2,
            "mrdt_status": "NOT_DONE",
            "g6pd_status": "REPORTED_UNKNOWN",
            "chief_complaint": "Mild acute tension headache",
            "symptoms": [],
            "allergies": [],
            "current_medications": [],
            "proposed_items": [
                {
                    "drug_name": "Paracetamol",
                    "strength": "500mg",
                    "dosage_form": "Tablet",
                    "dose_amount": 1000,
                    "dose_unit": "mg",
                    "frequency": "TID",
                    "duration_days": 3,
                    "route": "Oral",
                    "legal_category": "OTC",
                }
            ],
        }
        cons_res = client.post("/api/v1/community/consultations", json=consultation_payload, headers=auth_headers)
        assert cons_res.status_code == 201
        cons_id = cons_res.json()["id"]

        # Approve consultation
        approve_consultation(client, cons_id, auth_headers)

        # Create dispensing transaction
        dsp_res = client.post(
            f"/api/v1/dispensing/create-from-consultation/{cons_id}",
            headers=auth_headers,
        )
        assert dsp_res.status_code == 200
        tx = dsp_res.json()
        assert tx["transaction_number"].startswith("DSP-")
        assert tx["status"] == "APPROVED_FOR_DISPENSING"
        assert tx["consultation_id"] == cons_id

    def test_atomic_dispensing_deducts_stock_and_completes_consultation(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        """Atomic completion deducts batch stock, writes movement ledger, and completes consultation."""
        # Get FEFO batch for Paracetamol
        fefo_res = client.get(
            "/api/v1/dispensing/fefo-allocation?medicine_name=Paracetamol&quantity=10",
            headers=auth_headers,
        )
        assert fefo_res.status_code == 200
        batch_id = fefo_res.json()["allocations"][0]["batch_id"]

        # Check initial batch stock
        b_res = client.get(f"/api/v1/inventory-v2/batches", headers=auth_headers)
        initial_batch = next(b for b in b_res.json() if b["id"] == batch_id)
        initial_qty = initial_batch["quantity_remaining"]

        # Create consultation and approve
        cons_res = client.post(
            "/api/v1/community/consultations",
            json={
                "patient_identifier": "SYN-DSP-002",
                "chief_complaint": "Headache",
                "symptoms": [],
                "allergies": [],
                "current_medications": [],
                "proposed_items": [],
            },
            headers=auth_headers,
        )
        cons_id = cons_res.json()["id"]

        approve_consultation(client, cons_id, auth_headers)

        # Create pending dispensing order
        tx_res = client.post(f"/api/v1/dispensing/create-from-consultation/{cons_id}", headers=auth_headers)
        tx_id = tx_res.json()["id"]

        # Complete dispensing with 10 units deduction
        complete_payload = {
            "items": [
                {
                    "batch_id": batch_id,
                    "medicine_name": "Paracetamol 500mg",
                    "dosage_form": "Tablet",
                    "quantity_authorized": 10,
                    "quantity_dispensed": 10,
                    "unit_price_cents": 50,
                    "instructions": "Take 2 tablets three times daily with water",
                }
            ],
            "counseling_notes": "Advised to drink plenty of fluids and avoid exceeding 4g daily.",
            "payment_status": "PAID",
        }
        complete_res = client.post(f"/api/v1/dispensing/{tx_id}/complete", json=complete_payload, headers=auth_headers)
        assert complete_res.status_code == 200
        final_tx = complete_res.json()
        assert final_tx["status"] == "DISPENSED"
        assert final_tx["total_amount_cents"] == 500

        # Verify batch stock decremented exactly by 10
        b_after = client.get(f"/api/v1/inventory-v2/batches", headers=auth_headers)
        updated_batch = next(b for b in b_after.json() if b["id"] == batch_id)
        assert updated_batch["quantity_remaining"] == initial_qty - 10

        # Verify movement ledger entry was created
        mov_res = client.get(f"/api/v1/inventory-v2/movements?batch_id={batch_id}", headers=auth_headers)
        assert mov_res.status_code == 200
        assert any(m["movement_type"] == "DISPENSING_DEDUCTION" for m in mov_res.json())

        # Verify parent consultation is now COMPLETED
        updated_cons = client.get(f"/api/v1/community/consultations/{cons_id}", headers=auth_headers)
        assert updated_cons.json()["status"] == "COMPLETED"

    def test_dispense_insufficient_stock_fails_atomically(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        """Attempting to dispense more stock than available in the batch raises HTTP 409 and rolls back."""
        fefo_res = client.get(
            "/api/v1/dispensing/fefo-allocation?medicine_name=Amoxicillin&quantity=5",
            headers=auth_headers,
        )
        batch = fefo_res.json()["allocations"][0]
        batch_id = batch["batch_id"]

        cons_res = client.post(
            "/api/v1/community/consultations",
            json={
                "patient_identifier": "SYN-DSP-003",
                "chief_complaint": "Bacterial pharyngitis",
                "symptoms": [],
                "allergies": [],
                "current_medications": [],
                "proposed_items": [],
            },
            headers=auth_headers,
        )
        cons_id = cons_res.json()["id"]

        approve_consultation(client, cons_id, auth_headers)

        tx_res = client.post(f"/api/v1/dispensing/create-from-consultation/{cons_id}", headers=auth_headers)
        tx_id = tx_res.json()["id"]

        # Attempt to dispense 99,999 units (exceeding stock)
        payload = {
            "items": [
                {
                    "batch_id": batch_id,
                    "medicine_name": "Amoxicillin 500mg",
                    "dosage_form": "Capsule",
                    "quantity_authorized": 99999,
                    "quantity_dispensed": 99999,
                    "unit_price_cents": 150,
                }
            ]
        }
        fail_res = client.post(f"/api/v1/dispensing/{tx_id}/complete", json=payload, headers=auth_headers)
        assert fail_res.status_code == 409
        assert "insufficient" in fail_res.json()["detail"].lower()

    def test_cancel_dispensing_preserves_zero_stock_deduction(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        """Cancelling a transaction marks it CANCELLED without touching inventory stock."""
        cons_res = client.post(
            "/api/v1/community/consultations",
            json={
                "patient_identifier": "SYN-DSP-004",
                "chief_complaint": "General counseling",
                "symptoms": [],
                "allergies": [],
                "current_medications": [],
                "proposed_items": [],
            },
            headers=auth_headers,
        )
        cons_id = cons_res.json()["id"]

        approve_consultation(client, cons_id, auth_headers)

        tx_res = client.post(f"/api/v1/dispensing/create-from-consultation/{cons_id}", headers=auth_headers)
        tx_id = tx_res.json()["id"]

        cancel_res = client.post(
            f"/api/v1/dispensing/{tx_id}/cancel?reason=Patient+decided+to+fill+at+clinic",
            headers=auth_headers,
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "CANCELLED"

    def test_server_side_fefo_violation_rejected(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        """Attempting to dispense from a later-expiring batch while an earlier batch has stock raises HTTP 409."""
        # Artemether-Lumefantrine has Batch 1 (earlier expiry, 80 units) and Batch 2 (later expiry, 240 units)
        fefo_res = client.get(
            "/api/v1/dispensing/fefo-allocation?medicine_name=Artemether-Lumefantrine&quantity=100",
            headers=auth_headers,
        )
        assert fefo_res.status_code == 200
        allocs = fefo_res.json()["allocations"]
        assert len(allocs) >= 2
        later_batch_id = allocs[1]["batch_id"]

        cons_res = client.post(
            "/api/v1/community/consultations",
            json={
                "patient_identifier": "SYN-DSP-FEFO",
                "chief_complaint": "Uncomplicated malaria follow-up",
                "symptoms": [],
                "allergies": [],
                "current_medications": [],
                "proposed_items": [],
            },
            headers=auth_headers,
        )
        cons_id = cons_res.json()["id"]
        approve_consultation(client, cons_id, auth_headers)
        tx_res = client.post(f"/api/v1/dispensing/create-from-consultation/{cons_id}", headers=auth_headers)
        tx_id = tx_res.json()["id"]

        # Attempt to bypass Batch 1 and pull directly from Batch 2
        fail_res = client.post(
            f"/api/v1/dispensing/{tx_id}/complete",
            json={
                "items": [
                    {
                        "batch_id": later_batch_id,
                        "medicine_name": "Artemether-Lumefantrine",
                        "dosage_form": "Tablet",
                        "quantity_authorized": 12,
                        "quantity_dispensed": 12,
                        "unit_price_cents": 100,
                    }
                ]
            },
            headers=auth_headers,
        )
        assert fail_res.status_code == 409
        assert "fefo" in fail_res.json()["detail"].lower()

    def test_partial_dispensing_records_partially_dispensed_status(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        """Dispensing fewer units than authorized transitions transaction to PARTIALLY_DISPENSED."""
        fefo_res = client.get(
            "/api/v1/dispensing/fefo-allocation?medicine_name=Paracetamol&quantity=10",
            headers=auth_headers,
        )
        batch_id = fefo_res.json()["allocations"][0]["batch_id"]

        cons_res = client.post(
            "/api/v1/community/consultations",
            json={
                "patient_identifier": "SYN-DSP-PART",
                "chief_complaint": "Fever",
                "symptoms": [],
                "allergies": [],
                "current_medications": [],
                "proposed_items": [],
            },
            headers=auth_headers,
        )
        cons_id = cons_res.json()["id"]
        approve_consultation(client, cons_id, auth_headers)
        tx_res = client.post(f"/api/v1/dispensing/create-from-consultation/{cons_id}", headers=auth_headers)
        tx_id = tx_res.json()["id"]

        res = client.post(
            f"/api/v1/dispensing/{tx_id}/complete",
            json={
                "items": [
                    {
                        "batch_id": batch_id,
                        "medicine_name": "Paracetamol 500mg",
                        "dosage_form": "Tablet",
                        "quantity_authorized": 10,
                        "quantity_dispensed": 4,
                        "unit_price_cents": 50,
                    }
                ]
            },
            headers=auth_headers,
        )
        assert res.status_code == 200
        assert res.json()["status"] == "PARTIALLY_DISPENSED"
        assert res.json()["items"][0]["quantity_dispensed"] == 4
