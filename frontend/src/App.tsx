import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { CssBaseline, ThemeProvider } from "@mui/material";
import { socTheme } from "./theme/theme";
import { AuthProvider } from "./context/AuthContext";
import { WebSocketProvider } from "./context/WebSocketContext";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { Layout } from "./components/Layout";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LiveMonitoringPage } from "./pages/LiveMonitoringPage";
import { VideoUploadPage } from "./pages/VideoUploadPage";
import { IncidentsPage } from "./pages/IncidentsPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { CamerasPage } from "./pages/CamerasPage";
import { ModelsPage } from "./pages/ModelsPage";
import { AdminPage } from "./pages/AdminPage";

function withLayout(node: React.ReactNode, roles?: string[]) {
  return (
    <ProtectedRoute roles={roles}>
      <Layout>{node}</Layout>
    </ProtectedRoute>
  );
}

export const App: React.FC = () => {
  return (
    <ThemeProvider theme={socTheme}>
      <CssBaseline />
      <AuthProvider>
        <WebSocketProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/dashboard" element={withLayout(<DashboardPage />)} />
              <Route path="/live" element={withLayout(<LiveMonitoringPage />)} />
              <Route path="/upload" element={withLayout(<VideoUploadPage />)} />
              <Route path="/incidents" element={withLayout(<IncidentsPage />)} />
              <Route path="/analytics" element={withLayout(<AnalyticsPage />)} />
              <Route path="/cameras" element={withLayout(<CamerasPage />)} />
              <Route path="/models" element={withLayout(<ModelsPage />)} />
              <Route path="/admin" element={withLayout(<AdminPage />, ["admin"])} />
              <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Routes>
          </BrowserRouter>
        </WebSocketProvider>
      </AuthProvider>
    </ThemeProvider>
  );
};

export default App;
