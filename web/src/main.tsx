import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

// Fonts ship with the portal: it works on the local network without the internet.
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";

import App from "./App";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
