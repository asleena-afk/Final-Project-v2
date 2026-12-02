import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import ConfirmHost from "./components/Confirm";
import { SessionProvider } from "./session";
import "./styles.css";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <App />
        <ConfirmHost />
      </SessionProvider>
    </BrowserRouter>
  </React.StrictMode>
);
