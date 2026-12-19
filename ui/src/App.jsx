
import { useEffect, useRef, useState } from "react";
import {
  checkBackendHealth,
  uploadDataset,
  loadSelectedTable,
  closeDatasetSession,
} from "./services/api";
import "./App.css";

function App() {
  const [backend, setBackend] = useState(null);
  const [backendError, setBackendError] = useState("");

  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");

  // User selections must remain empty until explicitly chosen.
  const [selectedSheet, setSelectedSheet] = useState(null);
  const [selectedTable, setSelectedTable] = useState(null);

  const [selectedData, setSelectedData] = useState(null);
  const [loadingTable, setLoadingTable] = useState(false);

  const activeDatasetId = useRef(null);

  useEffect(() => {
    checkBackendHealth()
      .then(setBackend)
      .catch((err) => setBackendError(err.message));
  }, []);

  function handleFileChange(event) {
    const selectedFile = event.target.files[0];

    setFile(selectedFile || null);
    setResult(null);
    setError("");
    setSelectedSheet(null);
    setSelectedTable(null);
  }

  async function handleUpload(event) {
  event.preventDefault();

  if (!file) {
    setError("Please select a dataset first.");
    return;
  }

  setUploading(true);
  setError("");
  setSelectedSheet(null);
  setSelectedTable(null);
  setSelectedData(null);

  // Remember the previous dataset session.
  const previousDatasetId = activeDatasetId.current;

  // Clear the previous result from the UI.
  setResult(null);

  try {
    // Close the previous session before uploading a new dataset.
    if (previousDatasetId) {
      try {
        await closeDatasetSession(previousDatasetId);
        console.log("Previous dataset session closed.");
        activeDatasetId.current = null;
        const data = await uploadDataset(file);
        setResult(data);
        activeDatasetId.current = data.dataset_id;
      } catch (cleanupError) {
        console.warn(
          "Could not close previous dataset session:",
          cleanupError.message
        );
      }
    }

    // Upload and profile the new dataset.
    const data = await uploadDataset(file);

    setResult(data);
    activeDatasetId.current = data.dataset_id;

  } catch (err) {
    setError(err.message);

  } finally {
    setUploading(false);
  }
}

  function handleSheetSelection(sheetName) {
    setSelectedSheet(sheetName);
    setSelectedTable(null);
  }

  async function handleTableSelection(candidate) {
    setSelectedTable(candidate.candidate_id);
    setSelectedData(null);
    setError("");
    setLoadingTable(true);

    try {
      const data = await loadSelectedTable(result.dataset_id, {
        sheet_name: selectedSheet,
        header_row: candidate.header_row,
        column_indexes: candidate.column_indexes,
      });


      setSelectedData(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingTable(false);
    }
  }
  const activeProfile = result?.profiles.find(
    (profile) => profile.sheet_name === selectedSheet
  );

  const activeCandidate = activeProfile?.table_candidates.find(
    (candidate) => candidate.candidate_id === selectedTable
  );

  const activeRegion = activeProfile?.table_regions.find(
    (region) =>
      region.header_row === activeCandidate?.header_row &&
      JSON.stringify(region.column_indexes) ===
      JSON.stringify(activeCandidate?.column_indexes)
  );

  return (
    <main className="app-container">
      <header className="app-header">
        <div>
          <h1>SemantiDB</h1>
          <p>Conversational Data Analytics Platform</p>
        </div>

        <div className="backend-status">
          <span
            className={`status-dot ${backend ? "connected" : "disconnected"
              }`}
          />
          {backend
            ? "Backend connected"
            : backendError || "Connecting to backend..."}
        </div>
      </header>

      <section className="upload-section">
        <h2>Start with your data</h2>
        <p>
          Upload a CSV or Excel file to discover its structure
          and identify analytical tables.
        </p>

        <form onSubmit={handleUpload}>
          <div className="upload-box">
            <input
              type="file"
              accept=".csv,.xlsx,.xlsm"
              onChange={handleFileChange}
            />

            <p>
              Supported formats: CSV, XLSX and XLSM
            </p>

            {file && (
              <p className="selected-file">
                Selected: {file.name}
              </p>
            )}

            <button
              type="submit"
              disabled={!file || uploading}
            >
              {uploading ? "Profiling dataset..." : "Upload and Profile"}
            </button>
          </div>
        </form>

        {error && (
          <p className="error-message">{error}</p>
        )}
      </section>

      {result && (
        <section className="results-section">
          <h2>Profiling Results</h2>

          <p>
            File: <strong>{result.filename}</strong>
          </p>

          <p>
            Detected {result.profiles.length} worksheet(s).
          </p>

          {result.warnings.length > 0 && (
            <div className="warning-message">
              {result.warnings.map((warning, index) => (
                <p key={index}>{warning}</p>
              ))}
            </div>
          )}

          <h3>Available worksheets</h3>

          <div className="sheet-list">
            {result.profiles.map((profile) => {
              const recommendation =
                result.recommendations.find(
                  (item) =>
                    item.sheet_name === profile.sheet_name
                );

              return (
                <article
                  className={`sheet-card ${selectedSheet === profile.sheet_name
                    ? "selected"
                    : ""
                    }`}
                  key={profile.sheet_name}
                >
                  <h3>{profile.sheet_name}</h3>

                  <p>
                    Structure: {profile.structure_type}
                  </p>

                  <p>
                    Rows: {profile.data_row_count} |
                    Columns: {profile.total_columns}
                  </p>

                  <p>
                    Suitability:{" "}
                    {recommendation?.score ?? 0}/100
                  </p>

                  {recommendation?.recommended && (
                    <span className="recommendation">
                      Recommended
                    </span>
                  )}

                  <button
                    type="button"
                    onClick={() =>
                      handleSheetSelection(
                        profile.sheet_name
                      )
                    }
                  >
                    {selectedSheet === profile.sheet_name
                      ? "Selected"
                      : "Choose worksheet"}
                  </button>
                </article>
              );
            })}
          </div>

          {selectedSheet && (
            <section className="table-selection">
              <h3>
                Tables in {selectedSheet}
              </h3>

              {result.profiles
                .find(
                  (profile) =>
                    profile.sheet_name === selectedSheet
                )
                ?.table_candidates.map((candidate) => (
                  <article
                    className="table-card"
                    key={candidate.candidate_id}
                  >
                    <p>
                      Table: {candidate.candidate_id}
                    </p>
                    <p>
                      Header row: {candidate.header_row}
                    </p>
                    <p>
                      Confidence: {candidate.confidence}
                    </p>

                    <button
                      type="button"
                      onClick={() => handleTableSelection(candidate)}
                    >
                      {selectedTable === candidate.candidate_id
                        ? "Selected"
                        : "Choose table"}
                    </button>
                  </article>
                ))}

              {result.profiles.find(
                (profile) =>
                  profile.sheet_name === selectedSheet
              )?.table_candidates.length === 0 && (
                  <p>
                    No table candidates detected in this worksheet.
                  </p>
                )}
            </section>
          )}


          {selectedSheet && selectedTable && activeProfile && (
            <section className="table-preview">
              <h4>Selected table records</h4>

              {loadingTable && <p>Loading selected table...</p>}

              {selectedData && (
                <>
                  <p>Total records: {selectedData.row_count}</p>

                  <div className="preview-table-wrapper">
                    <table>
                      <thead>
                        <tr>
                          {selectedData.column_names.map((column) => (
                            <th key={column}>{column}</th>
                          ))}
                        </tr>
                      </thead>

                      <tbody>
                        {selectedData.rows.map((record, index) => (
                          <tr key={index}>
                            {selectedData.column_names.map((column) => (
                              <td key={column}>
                                {String(record[column] ?? "")}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {selectedData.warnings?.map((warning, index) => (
                    <p className="warning-message" key={index}>
                      {warning}
                    </p>
                  ))}
                </>
              )}</section>
          )}

        </section>
      )}
    </main>
  );
}

export default App;
