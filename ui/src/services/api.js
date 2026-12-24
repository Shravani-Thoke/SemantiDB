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

export async function getCleaningRecommendations(datasetId, selection) {
    const response = await fetch(
        `${API_BASE_URL}/api/cleaning/${datasetId}/recommendations`,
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
        throw new Error(
            data.detail || "Failed to generate cleaning recommendations."
        );
    }

    return data;
}

export async function previewCleaning(datasetId, selection, approvals) {
    const response = await fetch(
        `${API_BASE_URL}/api/cleaning/${datasetId}/preview`,
        {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                ...selection,
                approvals,
            }),
        }
    );

    const data = await response.json();

    if (!response.ok) {
        throw new Error(
            data.detail || "Failed to preview cleaning."
        );
    }

    return data;
}

export async function applyCleaning(
    datasetId,
    selection,
    approvals,
    expectedWorkingVersion
) {
    const response = await fetch(
        `${API_BASE_URL}/api/cleaning/${datasetId}/apply`,
        {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                ...selection,
                approvals,
                expected_working_version: expectedWorkingVersion,
            }),
        }
    );

    const data = await response.json();

    if (!response.ok) {
        throw new Error(
            data.detail || "Failed to apply cleaning."
        );
    }

    return data;
}

export async function undoCleaning(datasetId, selection) {
    const response = await fetch(
        `${API_BASE_URL}/api/cleaning/${datasetId}/undo`,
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
        throw new Error(data.detail || "Failed to undo cleaning.");
    }

    return data;
}

export async function redoCleaning(datasetId, selection) {
    const response = await fetch(
        `${API_BASE_URL}/api/cleaning/${datasetId}/redo`,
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
        throw new Error(data.detail || "Failed to redo cleaning.");
    }

    return data;
}

export async function resetCleaning(datasetId, selection) {
    const response = await fetch(
        `${API_BASE_URL}/api/cleaning/${datasetId}/reset`,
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
        throw new Error(data.detail || "Failed to reset cleaning.");
    }

    return data;
}

export async function validateCleaning(datasetId, selection) {
    const response = await fetch(
        `${API_BASE_URL}/api/cleaning/${datasetId}/validate`,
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
        throw new Error(
            data.detail || "Failed to validate cleaning."
        );
    }

    return data;
}

export async function exportCleanedData(datasetId, selection, format) {
    const response = await fetch(
        `${API_BASE_URL}/api/cleaning/${datasetId}/export`,
        {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                ...selection,
                format,
            }),
        }
    );

    if (!response.ok) {
        let message = "Failed to export cleaned data.";

        try {
            const errorData = await response.json();
            message = errorData.detail || message;
        } catch {
            // Keep default error message.
        }

        throw new Error(message);
    }

    const blob = await response.blob();

    const disposition = response.headers.get("Content-Disposition");
    const filenameMatch = disposition?.match(/filename="?([^"]+)"?/i);

    const filename =
        filenameMatch?.[1] || `cleaned_dataset.${format}`;

    return { blob, filename };
}