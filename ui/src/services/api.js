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
