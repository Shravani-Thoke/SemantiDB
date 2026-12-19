const API_BASE_URL = "http://127.0.0.1:8000";

export async function checkBackendHealth() {
    const response = await fetch(`${API_BASE_URL}/health`);

    if (!response.ok) {
        throw new Error("Backend connection failed");
    }

    return await response.json();
}

export async function uploadDataset(file) {
    const formData = new FormData();
    formData.append("file", file);

    const response = await fetch(
        `${API_BASE_URL}/api/ingestion/upload`,
        {
            method: "POST",
            body: formData,
        }
    );

    const data = await response.json();

    if (!response.ok) {
        throw new Error(
            data.detail || "Dataset upload failed."
        );
    }

    return data;
}
export async function loadSelectedTable(datasetId, selection) {
    const response = await fetch(
        `${API_BASE_URL}/api/ingestion/${datasetId}/table`,
        {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify(selection),
        }
    );

    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.detail || "Failed to load selected table.");
    }

    return data;
}

export async function closeDatasetSession(datasetId) {
    const response = await fetch(
        `${API_BASE_URL}/api/ingestion/${datasetId}`,
        {
            method: "DELETE",
        }
    );

    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.detail || "Failed to close dataset session.");
    }

    return data;
}