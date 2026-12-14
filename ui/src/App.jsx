import { useEffect, useState } from "react";
import { checkBackendHealth } from "./services/api";

function App() {
    const [backend, setBackend] = useState(null);
    const [error, setError] = useState("");

    useEffect(() => {
        checkBackendHealth()
            .then(setBackend)
            .catch((err) => setError(err.message));
    }, []);

    return (
        <div style={{ padding: "40px", fontFamily: "Arial" }}>
            <h1>SemantiDB</h1>
            <p>Conversational Data Analytics Platform</p>

            <h2>Backend Connection</h2>

            {backend && (
                <p style={{ color: "green" }}>
                    ✓ Connected — {backend.status}
                </p>
            )}

            {error && (
                <p style={{ color: "red" }}>
                    ✗ {error}
                </p>
            )}

            {!backend && !error && <p>Connecting...</p>}
        </div>
    );
}

export default App;
