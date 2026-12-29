import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import ConfirmHost from "./components/Confirm";
import WakingScreen from "./components/WakingScreen";
import { SessionProvider } from "./session";
import "./styles.css";

// Render's free plan puts the API to sleep; waking it takes up to a minute. Start that now, while the landing
// page is on screen, so the first real request does not wait for it.
fetch(`${import.meta.env.VITE_API_URL || "http://localhost:8000"}/health`).catch(() => {});

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <App />
        <ConfirmHost />
        <WakingScreen />
      </SessionProvider>
    </BrowserRouter>
  </React.StrictMode>
);
