import { useEffect, useRef, useState } from "react";
import {
  checkBackendHealth,
  uploadDataset,
  loadSelectedTable,
  closeDatasetSession,
  getCleaningRecommendations,
  previewCleaning,
  applyCleaning,
  undoCleaning,
  redoCleaning,
  resetCleaning,
  validateCleaning,
  exportCleanedData,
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

  const [cleaningData, setCleaningData] = useState(null);
  const [loadingCleaning, setLoadingCleaning] = useState(false);

  const [cleaningApprovals, setCleaningApprovals] = useState({});

  const [cleaningPreview, setCleaningPreview] = useState(null);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const [customCleaningValues, setCustomCleaningValues] = useState({});

  const [loadingApply, setLoadingApply] = useState(false);
  const [previewedApprovals, setPreviewedApprovals] = useState([]);

  const [loadingHistory, setLoadingHistory] = useState(false);

  const [validationData, setValidationData] = useState(null);
  const [loadingValidation, setLoadingValidation] = useState(false);

  const [exporting, setExporting] = useState(false);
  const [showExportMenu, setShowExportMenu] = useState(false);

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
    setCleaningData(null);
    setCleaningPreview(null);
    setCleaningApprovals({});
    setSelectedSheet(sheetName);
    setSelectedTable(null);
    setValidationData(null);
  }

  async function handleTableSelection(candidate) {

    setCleaningData(null);
    setCleaningPreview(null);
    setCleaningApprovals({});
    setValidationData(null);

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

  async function handleAnalyseDataQuality() {
    if (!result?.dataset_id || !selectedSheet || !activeCandidate) {
      return;
    }

    setLoadingCleaning(true);
    setCleaningData(null);
    setError("");

    try {
      const selection = {
        sheet_name: selectedSheet,
        header_row: activeCandidate.header_row,
        column_indexes: activeCandidate.column_indexes,
      };

      const data = await getCleaningRecommendations(
        result.dataset_id,
        selection
      );

      console.log("Cleaning API response:", data);
      console.log(
        "Full recommendations:",
        JSON.stringify(data.recommendations, null, 2)
      );

      setCleaningData(data);

    } catch (err) {
      setError(err.message || "Failed to analyse data quality.");
    } finally {
      setLoadingCleaning(false);
    }
  }

  function handleTreatmentChange(recommendationId, treatment) {
    setCleaningApprovals((previous) => ({
      ...previous,
      [recommendationId]: {
        approved: true,
        treatment,
        ...(treatment === "custom" && {
          value: customCleaningValues[recommendationId] ?? "",
        }),
      },
    }));

    setCleaningPreview(null);
    setPreviewedApprovals([]);
  }

  function handleCustomValueChange(recommendationId, value) {
    setCustomCleaningValues((previous) => ({
      ...previous,
      [recommendationId]: value,
    }));

    setCleaningApprovals((previous) => ({
      ...previous,
      [recommendationId]: {
        approved: true,
        treatment: "custom",
        value,
      },
    }));

    setCleaningPreview(null);
    setPreviewedApprovals([]);
  }

  function handleDuplicateApproval(recommendationId, approved) {
    setCleaningApprovals((previous) => ({
      ...previous,
      [recommendationId]: {
        approved,
        treatment: "remove_duplicates",
      },
    }));

    setCleaningPreview(null);
    setPreviewedApprovals([]);
  }

  async function handleLoadCleaningRecommendations() {
    if (!result || !selectedSheet || !activeCandidate) {
      setError("Please select a table first.");
      return;
    }

    setLoadingCleaning(true);
    setError("");

    try {
      const data = await getCleaningRecommendations(result.dataset_id, {
        sheet_name: selectedSheet,
        header_row: activeCandidate.header_row,
        column_indexes: activeCandidate.column_indexes,
      });

      setCleaningData(data);
      setCleaningApprovals({});
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingCleaning(false);
    }
  }

  async function handlePreviewCleaning() {
    if (!result?.dataset_id || !selectedSheet || !activeCandidate) {
      setError("Please select a table before previewing cleaning.");
      return;
    }

    setLoadingPreview(true);
    setError("");
    setCleaningPreview(null);
    setPreviewedApprovals([]);

    const selection = {
      sheet_name: selectedSheet,
      header_row: activeCandidate.header_row,
      column_indexes: activeCandidate.column_indexes,
    };

    try {
      const recommendations = cleaningData?.recommendations ?? [];

      const approvals = buildCleaningApprovals(
        recommendations,
        cleaningApprovals,
        customCleaningValues
      );

      if (approvals.length === 0) {
        throw new Error("Please select at least one cleaning operation.");
      }

      const preview = await previewCleaning(
        result.dataset_id,
        selection,
        approvals
      );

      setCleaningPreview(preview);
      setPreviewedApprovals(approvals);
    } catch (err) {
      setError(err.message || "Failed to generate cleaning preview.");
    } finally {
      setLoadingPreview(false);
    }
  }

  function buildCleaningApprovals(
    recommendations,
    cleaningApprovals,
    customCleaningValues
  ) {
    return recommendations.flatMap((recommendation) => {
      const recommendationId = recommendation.recommendation_id;

      // Missing-value treatment
      if (recommendation.issue_type === "missing_values") {
        const treatment =
          cleaningApprovals[recommendationId]?.treatment ??
          recommendation.treatment_options?.recommended_option_id;

        // Explicitly choosing leave unchanged means skip this operation.
        if (!treatment || treatment === "leave_unchanged") {
          return [];
        }

        const approval = {
          recommendation_id: recommendationId,
          approved: true,
          treatment,
        };

        if (treatment === "custom") {
          const rawValue =
            customCleaningValues[recommendationId] ??
            cleaningApprovals[recommendationId]?.value;

          if (rawValue === undefined || rawValue === "") {
            throw new Error("Please enter a custom replacement value.");
          }

          const numericValue = Number(rawValue);

          if (!Number.isFinite(numericValue)) {
            throw new Error("Please enter a valid numeric custom value.");
          }

          approval.value = numericValue;
        }

        return [approval];
      }

      // Duplicate-row treatment requires explicit checkbox approval.
      if (recommendation.issue_type === "duplicate_rows") {
        const approval = cleaningApprovals[recommendationId];

        if (approval?.approved) {
          return [{
            recommendation_id: recommendationId,
            approved: true,
            treatment: "remove_duplicates",
          }];
        }
      }

      return [];
    });
  }

  async function handleApplyCleaning() {
    if (
      !result?.dataset_id ||
      !selectedSheet ||
      !activeCandidate ||
      !cleaningPreview
    ) {
      setError("Generate a cleaning preview before applying changes.");
      return;
    }

    if (!previewedApprovals.length) {
      setError("No approved cleaning operations are available to apply.");
      return;
    }

    const confirmed = window.confirm(
      "Apply the reviewed cleaning changes to the working dataset?"
    );

    if (!confirmed) return;

    setLoadingApply(true);
    setError("");

    const selection = {
      sheet_name: selectedSheet,
      header_row: activeCandidate.header_row,
      column_indexes: activeCandidate.column_indexes,
    };

    try {
      const applied = await applyCleaning(
        result.dataset_id,
        selection,
        previewedApprovals,
        cleaningPreview.working_version
      );

      // Display the updated working dataset.
      setSelectedData({
        column_names: applied.columns,
        rows: applied.rows,
        row_count: applied.row_count,
        warnings: applied.warnings ?? [],
      });

      // The previous preview and approvals are no longer current.
      setCleaningPreview(null);
      setPreviewedApprovals([]);
      setCleaningApprovals({});
      setCustomCleaningValues({});
      setValidationData(null);

      // Fetch recommendations for the updated working dataset.
      try {
        const refreshed = await getCleaningRecommendations(
          result.dataset_id,
          selection
        );

        setCleaningData(refreshed);
      } catch (refreshError) {
        setError(
          `Cleaning was applied, but refreshing recommendations failed: ${refreshError.message}`
        );
      }
    } catch (err) {
      setError(
        err.message || "Failed to apply cleaning."
      );
    } finally {
      setLoadingApply(false);
    }
  }

  async function handleHistoryAction(action) {
    if (!result?.dataset_id || !selectedSheet || !activeCandidate) {
      setError("Please select a table first.");
      return;
    }

    if (loadingHistory || loadingApply || loadingPreview) {
      return;
    }

    setLoadingHistory(true);
    setError("");

    const selection = {
      sheet_name: selectedSheet,
      header_row: activeCandidate.header_row,
      column_indexes: activeCandidate.column_indexes,
    };

    try {
      const response =
        action === "undo"
          ? await undoCleaning(result.dataset_id, selection)
          : await redoCleaning(result.dataset_id, selection);

      // Synchronize the currently displayed working dataset.
      setSelectedData((previous) => ({
        ...previous,
        column_names: response.columns,
        rows: response.rows,
        row_count: response.row_count,
      }));

      // The previous preview is no longer valid.
      setCleaningPreview(null);
      setPreviewedApprovals([]);
      setCleaningApprovals({});
      setCustomCleaningValues({});
      setValidationData(null);

      // Refresh recommendations using the updated working dataset.
      const refreshed = await getCleaningRecommendations(
        result.dataset_id,
        selection
      );

      setCleaningData(refreshed);

      if (action === "undo" && !response.undone) {
        setError(response.message);
      } else if (action === "redo" && !response.redone) {
        setError(response.message);
      }
    } catch (err) {
      setError(
        err.message ||
        `Failed to ${action} cleaning operation.`
      );
    } finally {
      setLoadingHistory(false);
    }
  }

  async function handleResetCleaning() {
    if (!result?.dataset_id || !selectedSheet || !activeCandidate) {
      setError("Please select a table first.");
      return;
    }

    if (loadingHistory || loadingApply || loadingPreview || loadingCleaning) {
      return;
    }

    const confirmed = window.confirm(
      "Reset all cleaning changes? Your working dataset will return to its original selected-table state, and Undo/Redo history will be cleared."
    );

    if (!confirmed) return;

    setLoadingHistory(true);
    setError("");

    const selection = {
      sheet_name: selectedSheet,
      header_row: activeCandidate.header_row,
      column_indexes: activeCandidate.column_indexes,
    };

    try {
      const response = await resetCleaning(
        result.dataset_id,
        selection
      );

      setSelectedData((previous) => ({
        ...previous,
        column_names: response.columns,
        rows: response.rows,
        row_count: response.row_count,
      }));

      // Clear stale preview and approval state.
      setCleaningPreview(null);
      setPreviewedApprovals([]);
      setCleaningApprovals({});
      setCustomCleaningValues({});
      setValidationData(null);

      // Refresh recommendations from the restored working dataset.
      const refreshed = await getCleaningRecommendations(
        result.dataset_id,
        selection
      );

      setCleaningData(refreshed);
    } catch (err) {
      setError(err.message || "Failed to reset cleaning.");
    } finally {
      setLoadingHistory(false);
    }
  }

  async function handleValidateCleaning() {
    if (!result?.dataset_id || !selectedSheet || !activeCandidate) {
      setError("Please select a table first.");
      return;
    }

    if (
      loadingValidation ||
      loadingHistory ||
      loadingApply ||
      loadingPreview ||
      loadingCleaning ||
      loadingTable
    ) {
      return;
    }

    setLoadingValidation(true);
    setValidationData(null);
    setError("");

    const selection = {
      sheet_name: selectedSheet,
      header_row: activeCandidate.header_row,
      column_indexes: activeCandidate.column_indexes,
    };

    try {
      const response = await validateCleaning(
        result.dataset_id,
        selection
      );

      setValidationData(response);

    } catch (err) {
      setError(err.message || "Failed to validate dataset.");
    } finally {
      setLoadingValidation(false);
    }
  }
  function getIssueCount(value) {
    if (Array.isArray(value)) {
      return value.length;
    }

    if (typeof value === "number") {
      return value;
    }

    if (value && typeof value === "object") {
      return Object.keys(value).length;
    }

    return value ? 1 : 0;
  }

  async function handleExportCleanedData(format) {
    if (!result?.dataset_id || !selectedSheet || !activeCandidate) {
      setError("Please select a table before exporting.");
      return;
    }

    if (
      exporting ||
      loadingValidation ||
      loadingHistory ||
      loadingApply ||
      loadingPreview ||
      loadingCleaning ||
      loadingTable
    ) {
      return;
    }

    setExporting(true);
    setShowExportMenu(false);
    setError("");

    const selection = {
      sheet_name: selectedSheet,
      header_row: activeCandidate.header_row,
      column_indexes: activeCandidate.column_indexes,
    };

    try {
      const { blob, filename } = await exportCleanedData(
        result.dataset_id,
        selection,
        format
      );

      const downloadUrl = window.URL.createObjectURL(blob);

      const link = document.createElement("a");
      link.href = downloadUrl;
      link.download = filename;

      document.body.appendChild(link);
      link.click();
      link.remove();

      window.setTimeout(() => {
        window.URL.revokeObjectURL(downloadUrl);
      }, 1000);

    } catch (err) {
      setError(err.message || "Failed to export cleaned data.");
    } finally {
      setExporting(false);
    }
  }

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

              <div className="history-controls">
                <button
                  type="button"
                  onClick={() => handleHistoryAction("undo")}
                  disabled={
                    loadingHistory ||
                    loadingApply ||
                    loadingPreview ||
                    loadingCleaning ||
                    loadingTable
                  }
                >
                  {loadingHistory ? "Processing..." : "Undo"}
                </button>

                <button
                  type="button"
                  onClick={() => handleHistoryAction("redo")}
                  disabled={
                    loadingHistory ||
                    loadingApply ||
                    loadingPreview ||
                    loadingCleaning ||
                    loadingTable
                  }
                >
                  {loadingHistory ? "Processing..." : "Redo"}
                </button>
                <button
                  type="button"
                  onClick={handleResetCleaning}
                  disabled={
                    loadingHistory ||
                    loadingApply ||
                    loadingPreview ||
                    loadingCleaning ||
                    loadingTable
                  }
                >
                  {loadingHistory ? "Processing..." : "Reset to Original"}
                </button>
              </div>

              <button
                onClick={handleAnalyseDataQuality}
                disabled={loadingCleaning || loadingTable || !selectedData}
              >
                {loadingCleaning ? "Analysing..." : "Analyse Data Quality"}
              </button>
              <button
                type="button"
                onClick={handleValidateCleaning}
                disabled={
                  loadingValidation ||
                  loadingHistory ||
                  loadingApply ||
                  loadingPreview ||
                  loadingCleaning ||
                  loadingTable ||
                  !selectedData
                }
              >
                {loadingValidation ? "Validating..." : "Validate Data"}
              </button>

              {validationData && (
                <section className="validation-results">
                  <h3>Data Validation Results</h3>

                  <h4>
                    {validationData.validation_passed
                      ? "Validation Passed"
                      : "Issues Found"}
                  </h4>

                  <p>{validationData.message}</p>

                  <p><strong>File:</strong> {validationData.filename}</p>
                  <p><strong>Rows checked:</strong> {validationData.row_count}</p>
                  <p>
                    <strong>Working version checked:</strong>{" "}
                    {validationData.working_version}
                  </p>

                  <h4>Issue Summary</h4>

                  <ul>
                    <li>
                      Missing-value entries:{" "}
                      {getIssueCount(
                        validationData.quality_report?.missing_values
                      )}
                    </li>

                    <li>
                      Duplicate rows:{" "}
                      {validationData.quality_report?.duplicate_rows?.count ?? 0}
                    </li>

                    <li>
                      Inconsistent-value entries:{" "}
                      {getIssueCount(
                        validationData.quality_report?.inconsistent_values
                      )}
                    </li>
                  </ul>

                  <h4>Detailed Quality Report</h4>

                  <pre>
                    {JSON.stringify(validationData.quality_report, null, 2)}
                  </pre>

                  {validationData.warnings?.length > 0 && (
                    <>
                      <h4>Warnings</h4>
                      <ul>
                        {validationData.warnings.map((warning, index) => (
                          <li key={index}>{warning}</li>
                        ))}
                      </ul>
                    </>
                  )}
                </section>
              )}

              <div className="export-dropdown">

                <button
                  type="button"
                  className="export-main-button"
                  onClick={() => setShowExportMenu((prev) => !prev)}
                  disabled={
                    exporting ||
                    loadingValidation ||
                    loadingHistory ||
                    loadingApply ||
                    loadingPreview ||
                    loadingCleaning ||
                    loadingTable ||
                    !selectedData
                  }
                  aria-expanded={showExportMenu}
                >
                  {exporting ? "Exporting..." : "Export Cleaned Data"}

                  <span className="dropdown-arrow">
                    {showExportMenu ? "▲" : "▼"}
                  </span>
                </button>

                {showExportMenu && !exporting && (
                  <div className="export-menu">

                    <button
                      type="button"
                      className="export-menu-item"
                      onClick={() => handleExportCleanedData("csv")}
                    >
                      <span>📄</span>
                      <span>
                        <strong>Export as CSV</strong>
                        <small>Download .csv file</small>
                      </span>
                    </button>

                    <button
                      type="button"
                      className="export-menu-item"
                      onClick={() => handleExportCleanedData("xlsx")}
                    >
                      <span>📊</span>
                      <span>
                        <strong>Export as Excel</strong>
                        <small>Download .xlsx file</small>
                      </span>
                    </button>

                  </div>
                )}

              </div>

              {cleaningData && (
                <section className="cleaning-results">
                  <h3>Data Quality Overview</h3>

                  <p>
                    Rows: {cleaningData.row_count}
                  </p>

                  <p>
                    Working version: {cleaningData.working_version}
                  </p>

                  <h4>Recommendations</h4>

                  {cleaningData.recommendations?.length > 0 ? (
                    <div className="cleaning-recommendations">
                      <ul>
                        {cleaningData.recommendations.map((recommendation) => (
                          <li key={recommendation.recommendation_id}>
                            <strong>
                              {recommendation.issue_type === "missing_values"
                                ? "Missing Values"
                                : recommendation.issue_type === "duplicate_rows"
                                  ? "Duplicate Rows"
                                  : recommendation.issue_type}
                            </strong>

                            {recommendation.column && (
                              <p>Column: {recommendation.column}</p>
                            )}

                            <p>
                              Affected rows:{" "}
                              {recommendation.affected_row_indexes?.join(", ") || "Not specified"}
                            </p>

                            {recommendation.issue_type === "missing_values" &&
                              recommendation.treatment_options?.options && (
                                <div className="treatment-options">
                                  <label>Choose treatment:</label>

                                  <select
                                    value={
                                      cleaningApprovals[recommendation.recommendation_id]?.treatment ||
                                      recommendation.treatment_options.recommended_option_id
                                    }
                                    onChange={(event) =>
                                      handleTreatmentChange(
                                        recommendation.recommendation_id,
                                        event.target.value
                                      )
                                    }
                                  >
                                    {recommendation.treatment_options.options.map((option) => (
                                      <option key={option.option_id} value={option.option_id}>
                                        {option.label}
                                        {option.value !== null ? ` (${option.value})` : ""}
                                      </option>
                                    ))}
                                  </select>

                                  {(
                                    cleaningApprovals[recommendation.recommendation_id]?.treatment ||
                                    recommendation.treatment_options.recommended_option_id
                                  ) === "custom" && (
                                      <div className="custom-treatment-input">
                                        <label>Enter replacement value:</label>

                                        <input
                                          type="number"
                                          value={customCleaningValues[recommendation.recommendation_id] ?? ""}
                                          onChange={(event) =>
                                            handleCustomValueChange(
                                              recommendation.recommendation_id,
                                              event.target.value
                                            )
                                          }
                                          placeholder="Enter a numeric value"
                                        />
                                      </div>
                                    )}

                                  <p>
                                    {recommendation.treatment_options.recommendation_explanation}
                                  </p>
                                </div>
                              )}

                            {recommendation.issue_type === "duplicate_rows" && (
                              <label>
                                <input
                                  type="checkbox"
                                  checked={
                                    cleaningApprovals[recommendation.recommendation_id]?.approved ?? false
                                  }
                                  onChange={(event) =>
                                    handleDuplicateApproval(
                                      recommendation.recommendation_id,
                                      event.target.checked
                                    )
                                  }
                                />
                                Approve removal of duplicate rows
                              </label>
                            )}
                          </li>
                        ))}
                      </ul>

                      {/* Preview button */}
                      <button
                        onClick={handlePreviewCleaning}
                        disabled={loadingPreview}
                      >
                        {loadingPreview
                          ? "Generating preview..."
                          : "Preview Cleaning"}
                      </button>

                      {/* Preview results */}
                      {cleaningPreview && (
                        <section className="cleaning-preview">
                          <h3>Cleaning Preview</h3>

                          <p>Original rows: {cleaningPreview.original_row_count}</p>
                          <p>Proposed rows: {cleaningPreview.proposed_row_count}</p>
                          <p>
                            Changed cells: {cleaningPreview.changed_cells?.length ?? 0}
                          </p>

                          {cleaningPreview.changed_cells?.length > 0 && (
                            <ul>
                              {cleaningPreview.changed_cells.map((change, index) => (
                                <li key={`${change.recommendation_id}-${change.row_index}-${index}`}>
                                  <strong>{change.column}</strong>

                                  <p>Row: {change.row_index}</p>

                                  <p>
                                    Before: {String(change.before ?? "Missing")}
                                  </p>

                                  <p>
                                    After: {String(change.after ?? "Missing")}
                                  </p>
                                </li>
                              ))}
                            </ul>
                          )}
                          {cleaningPreview.removed_rows?.length > 0 && (
                            <ul>
                              {cleaningPreview.removed_rows.map((row, index) => (
                                <li key={`${row.recommendation_id}-${row.row_index}-${index}`}>
                                  Row {row.row_index}: {JSON.stringify(row.original_row)}
                                </li>
                              ))}
                            </ul>
                          )}

                          <h4>Proposed Cleaned Dataset</h4>

                          <div className="preview-table-wrapper">
                            <table>
                              <thead>
                                <tr>
                                  {cleaningPreview.columns.map((column) => (
                                    <th key={column}>{column}</th>
                                  ))}
                                </tr>
                              </thead>

                              <tbody>
                                {cleaningPreview.proposed_cleaned_table.map((row, index) => (
                                  <tr key={index}>
                                    {cleaningPreview.columns.map((column) => {
                                      const changed = cleaningPreview.changed_cells?.some(
                                        (change) =>
                                          change.row_index === index &&
                                          change.column === column
                                      );

                                      return (
                                        <td
                                          key={column}
                                          className={changed ? "changed-cell" : ""}
                                        >
                                          {String(row[column] ?? "")}
                                          {changed && <strong> (Updated)</strong>}
                                        </td>
                                      );
                                    })}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>

                          <h4>Proposed Changes</h4>

                          {cleaningPreview.audit_log?.length > 0 ? (
                            <ul>
                              {cleaningPreview.audit_log.map((entry, index) => (
                                <li key={index}>
                                  <strong>
                                    {entry.recommendation_id || "Cleaning operation"}
                                  </strong>

                                  {entry.row_index !== undefined && (
                                    <p>Row: {entry.row_index}</p>
                                  )}

                                  {entry.original_row && (
                                    <p>
                                      Original row: {JSON.stringify(entry.original_row)}
                                    </p>
                                  )}

                                  <pre>{JSON.stringify(entry, null, 2)}</pre>
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <p>No changes were proposed.</p>
                          )}

                          <p>Review the proposed changes before applying them.</p>

                          {cleaningPreview.removed_rows?.length > 0 && (
                            <div className="removed-rows">
                              <h4>Removed Duplicate Records</h4>

                              <ul>
                                {cleaningPreview.removed_rows.map((row, index) => (
                                  <li key={`${row.recommendation_id}-${row.row_index}-${index}`}>
                                    <p>Row: {row.row_index}</p>
                                    <pre>{JSON.stringify(row.original_row, null, 2)}</pre>
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {cleaningPreview && (
                            <button
                              type="button"
                              onClick={handleApplyCleaning}
                              disabled={loadingApply || !previewedApprovals.length}
                            >
                              {loadingApply ? "Applying cleaning..." : "Apply Cleaning"}
                            </button>
                          )}
                        </section>
                      )}
                    </div>
                  ) : (
                    <p>No cleaning recommendations returned.</p>
                  )}
                </section>
              )}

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

