
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from api.routes import ingestion
from engine.storage.session_manager import DatasetSessionManager

from engine.ingest.models import SheetProfile, TableRegionProfile

client = TestClient(app, raise_server_exceptions=True)


def test_csv_upload_success():
    csv_content = (
        "Date,Product,Quantity,Revenue\n"
        "2026-12-01,Laptop,5,250000\n"
        "2026-12-02,Mouse,20,10000\n"
    )

    response = client.post(
        "/api/ingestion/upload",
        files={"file": ("sales.csv", csv_content, "text/csv")},
    )
    print("STATUS:", response.status_code)
    print("RESPONSE:", response.text)

    assert response.status_code == 200

    data = response.json()
    assert "dataset_id" in data
    saved_session = ingestion.session_manager.get_session(data["dataset_id"])

    assert saved_session["profiles"] == data["profiles"]

    saved_session = ingestion.session_manager.get_session(
        data["dataset_id"]
    )

    assert saved_session["original_filename"] == "sales.csv"
    assert saved_session["original_path"].read_bytes() == (
        csv_content.encode("utf-8")
    )
    assert data["file_type"] == "csv"
    assert data["profiles"][0]["sheet_name"] == "sales"
    assert data["profiles"][0]["structure_type"] == "transaction_table"
    assert data["profiles"][0]["column_names"] == [
        "Date", "Product", "Quantity", "Revenue"
    ]


def test_excel_upload_success():
    excel_path = Path(__file__).parent / "sample_sales.xlsx"

    with excel_path.open("rb") as file:
        response = client.post(
            "/api/ingestion/upload",
            files={
                "file": (
                    "sample_sales.xlsx",
                    file,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )

    assert response.status_code == 200

    data = response.json()
    assert data["file_type"] == "excel"

    sheet_names = [
        profile["sheet_name"] for profile in data["profiles"]
    ]

    assert sheet_names == ["Instructions", "Sales Data", "Summary"]

    recommendations = data["recommendations"]
    assert recommendations[0]["sheet_name"] == "Sales Data"
    assert recommendations[0]["recommended"] is True
    assert all(
        item["recommended"] is False
        for item in recommendations[1:]
    )


def test_unsupported_extension():
    response = client.post(
        "/api/ingestion/upload",
        files={"file": ("data.txt", b"some text", "text/plain")},
    )

    assert response.status_code == 400


def test_empty_file():
    response = client.post(
        "/api/ingestion/upload",
        files={"file": ("empty.csv", b"", "text/csv")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "The uploaded file is empty."


def test_oversized_file(monkeypatch):
    monkeypatch.setattr(ingestion, "MAX_UPLOAD_SIZE", 10)

    response = client.post(
        "/api/ingestion/upload",
        files={"file": ("large.csv", b"x" * 11, "text/csv")},
    )

    assert response.status_code == 413


def test_malformed_excel():
    response = client.post(
        "/api/ingestion/upload",
        files={
            "file": (
                "malformed.xlsx",
                b"This is not a valid Excel workbook",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 400


def test_malformed_csv():
    csv_content = (
        'Date,Product,Quantity,Revenue\n'
        '2026-12-01,Laptop,5,250000\n'
        '"2026-12-02,Mouse,20,10000\n'
        '2026-12-03,Keyboard,10,15000\n'
    )

    response = client.post(
        "/api/ingestion/upload",
        files={"file": ("malformed.csv", csv_content, "text/csv")},
    )

    assert response.status_code == 400

def test_failed_profiling_removes_session(tmp_path, monkeypatch):
    manager = DatasetSessionManager(tmp_path)

    monkeypatch.setattr(
        ingestion,
        "session_manager",
        manager,
    )

    def fail_profiling(file_path):
        raise ValueError("Simulated profiling failure")

    monkeypatch.setattr(
        ingestion,
        "profile_csv",
        fail_profiling,
    )

    response = client.post(
        "/api/ingestion/upload",
        files={
            "file": (
                "sales.csv",
                "Date,Product\n2026-12-01,Laptop\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 400
    assert list(tmp_path.iterdir()) == []

def test_select_table_loads_complete_csv(tmp_path, monkeypatch):
    manager = DatasetSessionManager(tmp_path)
    monkeypatch.setattr(ingestion, "session_manager", manager)

    # Use deterministic profiling metadata for this API test.
    def fake_profile_csv(file_path):
        return [
            SheetProfile(
                sheet_name="sales",
                table_regions=[
                    TableRegionProfile(
                        header_row=1,
                        first_data_row=2,
                        last_data_row=1000,
                        column_indexes=[0, 1],
                        column_names=["Product", "Revenue"],
                    )
                ],
            )
        ]

    monkeypatch.setattr(ingestion, "profile_csv", fake_profile_csv)

    csv_content = "Product,Revenue\n" + "".join(
        f"Product {index},{index * 100}\n"
        for index in range(1, 1201)
    )

    upload_response = client.post(
        "/api/ingestion/upload",
        files={"file": ("sales.csv", csv_content, "text/csv")},
    )

    assert upload_response.status_code == 200
    dataset_id = upload_response.json()["dataset_id"]

    response = client.post(
        f"/api/ingestion/{dataset_id}/table",
        json={
            "sheet_name": "sales",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 200

    data = response.json()
    assert data["row_count"] == 1200
    assert data["rows"][-1]["Product"] == "Product 1200"
    assert data["rows"][-1]["Revenue"] == "120000"


def test_select_table_rejects_undetected_table(tmp_path, monkeypatch):
    manager = DatasetSessionManager(tmp_path)
    monkeypatch.setattr(ingestion, "session_manager", manager)

    def fake_profile_csv(file_path):
        return [
            SheetProfile(
                sheet_name="sales",
                table_regions=[
                    TableRegionProfile(
                        header_row=1,
                        first_data_row=2,
                        last_data_row=2,
                        column_indexes=[0, 1],
                        column_names=["Product", "Revenue"],
                    )
                ],
            )
        ]

    monkeypatch.setattr(ingestion, "profile_csv", fake_profile_csv)

    upload_response = client.post(
        "/api/ingestion/upload",
        files={
            "file": (
                "sales.csv",
                "Product,Revenue\nLaptop,50000\n",
                "text/csv",
            )
        },
    )

    dataset_id = upload_response.json()["dataset_id"]

    response = client.post(
        f"/api/ingestion/{dataset_id}/table",
        json={
            "sheet_name": "sales",
            "header_row": 1,
            "column_indexes": [0, 5],
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Selected table does not match a detected table."
    )


def test_close_dataset_session(tmp_path, monkeypatch):
    manager = DatasetSessionManager(tmp_path)
    monkeypatch.setattr(ingestion, "session_manager", manager)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,50000\n",
    )

    response = client.delete(
        f"/api/ingestion/{session['dataset_id']}"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "closed"
    assert not (tmp_path / session["dataset_id"]).exists()


def test_close_unknown_session_returns_404(tmp_path, monkeypatch):
    manager = DatasetSessionManager(tmp_path)
    monkeypatch.setattr(ingestion, "session_manager", manager)

    response = client.delete(
        "/api/ingestion/00000000-0000-0000-0000-000000000000"
    )

    assert response.status_code == 404


def test_close_invalid_session_id_returns_400(tmp_path, monkeypatch):
    manager = DatasetSessionManager(tmp_path)
    monkeypatch.setattr(ingestion, "session_manager", manager)

    response = client.delete(
        "/api/ingestion/not-a-valid-id"
    )

    assert response.status_code == 400


def test_select_table_invalid_session_id_returns_400():
    response = client.post(
        "/api/ingestion/not-a-valid-id/table",
        json={
            "sheet_name": "sales",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 400
