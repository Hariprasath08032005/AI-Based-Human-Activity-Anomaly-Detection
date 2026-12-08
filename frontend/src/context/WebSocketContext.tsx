import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { Alert, Snackbar } from "@mui/material";
import { api, NotificationItem } from "../api/client";
import { useAuth } from "./AuthContext";

interface WebSocketContextValue {
  alerts: NotificationItem[];
  unacknowledgedCount: number;
  refreshAlerts: () => Promise<void>;
  acknowledgeAlert: (id: number) => Promise<void>;
}

const WebSocketContext = createContext<WebSocketContextValue | undefined>(undefined);

export const WebSocketProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { token } = useAuth();
  const [alerts, setAlerts] = useState<NotificationItem[]>([]);
  const [toast, setToast] = useState<{ open: boolean; text: string; severity: "warning" | "error" | "info" }>({
    open: false,
    text: "",
    severity: "warning",
  });

  const refreshAlerts = useCallback(async () => {
    if (!token) return;
    try {
      const res = await api.get<NotificationItem[]>("/alerts", { params: { limit: 30 } });
      setAlerts(res.data);
    } catch {
      // ignore transient poll errors
    }
  }, [token]);

  const acknowledgeAlert = async (id: number) => {
    await api.post(`/alerts/${id}/acknowledge`);
    await refreshAlerts();
  };

  useEffect(() => {
    if (!token) {
      setAlerts([]);
      return;
    }
    refreshAlerts();

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/api/v1/ws/alerts?token=${encodeURIComponent(
      token
    )}`;
    const ws = new WebSocket(wsUrl);

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === "new_incident") {
          setToast({
            open: true,
            text: `${data.title}: ${data.message}`,
            severity: data.severity === "critical" || data.severity === "high" ? "error" : "warning",
          });
          refreshAlerts();
        }
      } catch {
        // ignore non-json
      }
    };

    return () => {
      ws.close();
    };
  }, [token, refreshAlerts]);

  const unacknowledgedCount = alerts.filter((a) => !a.is_acknowledged).length;

  return (
    <WebSocketContext.Provider
      value={{ alerts, unacknowledgedCount, refreshAlerts, acknowledgeAlert }}
    >
      {children}
      <Snackbar
        open={toast.open}
        autoHideDuration={6000}
        onClose={() => setToast((prev) => ({ ...prev, open: false }))}
        anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
      >
        <Alert
          severity={toast.severity}
          variant="filled"
          onClose={() => setToast((prev) => ({ ...prev, open: false }))}
        >
          {toast.text}
        </Alert>
      </Snackbar>
    </WebSocketContext.Provider>
  );
};

export const useAlerts = () => {
  const ctx = useContext(WebSocketContext);
  if (!ctx) throw new Error("useAlerts must be used inside WebSocketProvider");
  return ctx;
};
