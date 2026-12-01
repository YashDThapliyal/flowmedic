import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { MotionConfig } from "motion/react";
import { AppShell } from "./app/AppShell";
import { DataProvider } from "./lib/data";
import { LayoutProvider } from "./lib/layout";
import { ToolbarProvider } from "./lib/toolbar";
import { CaseIndexProvider } from "./lib/caseIndex";
import { FeedbackProvider } from "./lib/feedback";
import { applyTheme } from "./lib/theme";
import { Review } from "./views/Review";
import { CaseView } from "./views/CaseView";
import { Performance } from "./views/Performance";
import { Audit } from "./views/Audit";
import "./styles.css";

applyTheme();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MotionConfig reducedMotion="user">
      <BrowserRouter>
        <DataProvider>
          <LayoutProvider>
            <ToolbarProvider>
              <CaseIndexProvider>
              <FeedbackProvider>
                <AppShell>
                  <Routes>
                    <Route path="/" element={<Review />} />
                    <Route path="/run/:runId" element={<CaseView />} />
                    <Route path="/performance" element={<Performance />} />
                    <Route path="/performance/:view" element={<Performance />} />
                    <Route path="/performance/compare/:caseId" element={<Performance />} />
                    <Route path="/audit" element={<Audit />} />
                    <Route path="/results" element={<Navigate to="/performance" replace />} />
                    <Route path="/bins" element={<Navigate to="/" replace />} />
                    <Route path="*" element={<Navigate to="/" replace />} />
                  </Routes>
                </AppShell>
              </FeedbackProvider>
              </CaseIndexProvider>
            </ToolbarProvider>
          </LayoutProvider>
        </DataProvider>
      </BrowserRouter>
    </MotionConfig>
  </StrictMode>,
);
