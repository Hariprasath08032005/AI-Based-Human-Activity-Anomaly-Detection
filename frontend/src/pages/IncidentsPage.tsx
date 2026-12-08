import React, { useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Grid,
  MenuItem,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { Download } from "@mui/icons-material";
import { api, authUrlWithToken, Camera, Incident } from "../api/client";
import { useAuth } from "../context/AuthContext";

export const IncidentsPage: React.FC = () => {
  const { hasRole } = useAuth();
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [selected, setSelected] = useState<Incident | null>(null);

  const [filterCamera, setFilterCamera] = useState<string>("");
  const [filterSeverity, setFilterSeverity] = useState<string>("");
  const [filterStatus, setFilterStatus] = useState<string>("");

  const [decision, setDecision] = useState<"true_alert" | "false_alarm">("true_alert");
  const [notes, setNotes] = useState("");
  const [suggestedThreshold, setSuggestedThreshold] = useState<string>("");
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  const loadIncidents = async () => {
    const params: Record<string, string> = {};
    if (filterCamera) params.camera_id = filterCamera;
    if (filterSeverity) params.severity = filterSeverity;
    if (filterStatus) params.status = filterStatus;
    const res = await api.get<Incident[]>("/incidents", { params });
    setIncidents(res.data);
    if (selected) {
      const updated = res.data.find((i) => i.id === selected.id) || res.data[0] || null;
      setSelected(updated);
    } else if (res.data.length > 0) {
      setSelected(res.data[0]);
    }
  };

  useEffect(() => {
    api.get<Camera[]>("/cameras").then((r) => setCameras(r.data));
  }, []);

  useEffect(() => {
    loadIncidents();
  }, [filterCamera, filterSeverity, filterStatus]);

  const submitReview = async () => {
    if (!selected) return;
    setFeedbackMsg(null);
    await api.post(`/incidents/${selected.id}/review`, {
      decision,
      notes: notes || undefined,
      suggested_threshold: suggestedThreshold ? Number(suggestedThreshold) : undefined,
    });
    setNotes("");
    setSuggestedThreshold("");
    setFeedbackMsg("Operator review recorded.");
    await loadIncidents();
  };

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Incident Management & Review
      </Typography>

      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
          <TextField
            select
            size="small"
            label="Camera"
            value={filterCamera}
            onChange={(e) => setFilterCamera(e.target.value)}
            sx={{ minWidth: 180 }}
          >
            <MenuItem value="">All Cameras</MenuItem>
            {cameras.map((c) => (
              <MenuItem key={c.id} value={String(c.id)}>
                {c.name}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            select
            size="small"
            label="Severity"
            value={filterSeverity}
            onChange={(e) => setFilterSeverity(e.target.value)}
            sx={{ minWidth: 150 }}
          >
            <MenuItem value="">All</MenuItem>
            <MenuItem value="low">Low</MenuItem>
            <MenuItem value="medium">Medium</MenuItem>
            <MenuItem value="high">High</MenuItem>
            <MenuItem value="critical">Critical</MenuItem>
          </TextField>
          <TextField
            select
            size="small"
            label="Status"
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="">All</MenuItem>
            <MenuItem value="unreviewed">Unreviewed</MenuItem>
            <MenuItem value="true_alert">True Alert</MenuItem>
            <MenuItem value="false_alarm">False Alarm</MenuItem>
          </TextField>
        </CardContent>
      </Card>

      <Grid container spacing={3}>
        <Grid item xs={12} lg={7}>
          <Card>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Detected Incidents ({incidents.length})
              </Typography>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>ID</TableCell>
                    <TableCell>Camera</TableCell>
                    <TableCell>Window</TableCell>
                    <TableCell>Peak Score</TableCell>
                    <TableCell>Severity</TableCell>
                    <TableCell>Status</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {incidents.map((inc) => (
                    <TableRow
                      key={inc.id}
                      hover
                      selected={selected?.id === inc.id}
                      onClick={() => setSelected(inc)}
                      sx={{ cursor: "pointer" }}
                    >
                      <TableCell>#{inc.id}</TableCell>
                      <TableCell>{inc.camera_name || `Cam ${inc.camera_id}`}</TableCell>
                      <TableCell>
                        {inc.start_timestamp_sec.toFixed(1)}s–{inc.end_timestamp_sec.toFixed(1)}s
                      </TableCell>
                      <TableCell>{inc.peak_score.toFixed(3)}</TableCell>
                      <TableCell>
                        <Chip
                          label={inc.severity}
                          size="small"
                          color={inc.severity === "critical" || inc.severity === "high" ? "error" : "warning"}
                        />
                      </TableCell>
                      <TableCell>
                        <Chip
                          label={inc.status}
                          size="small"
                          color={
                            inc.status === "true_alert"
                              ? "success"
                              : inc.status === "false_alarm"
                              ? "default"
                              : "info"
                          }
                        />
                      </TableCell>
                    </TableRow>
                  ))}
                  {incidents.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={6} align="center">
                        No incidents match the selected filters.
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} lg={5}>
          {selected ? (
            <Card>
              <CardContent sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
                <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <Typography variant="h6">Incident #{selected.id}</Typography>
                  <Button
                    size="small"
                    variant="outlined"
                    startIcon={<Download />}
                    href={authUrlWithToken(`/incidents/${selected.id}/report/pdf`)}
                    target="_blank"
                  >
                    PDF Report
                  </Button>
                </Box>

                {selected.clip_storage_key ? (
                  <video
                    key={selected.id}
                    src={authUrlWithToken(`/incidents/${selected.id}/clip`)}
                    controls
                    style={{ width: "100%", borderRadius: 8, background: "#000" }}
                  />
                ) : selected.thumbnail_key ? (
                  <img
                    src={authUrlWithToken(`/incidents/${selected.id}/thumbnail`)}
                    alt="Incident frame"
                    style={{ width: "100%", borderRadius: 8 }}
                  />
                ) : null}

                <Typography variant="body2">{selected.explanation}</Typography>

                <Typography variant="caption" color="text.secondary">
                  Peak Score: <strong>{selected.peak_score.toFixed(4)}</strong> • Threshold:{" "}
                  {selected.threshold_used.toFixed(4)} • Window:{" "}
                  {selected.start_timestamp_sec.toFixed(2)}s –{" "}
                  {selected.end_timestamp_sec.toFixed(2)}s
                </Typography>

                {feedbackMsg && <Alert severity="success">{feedbackMsg}</Alert>}

                {hasRole("admin", "operator") && (
                  <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5, pt: 1 }}>
                    <Typography variant="subtitle2">Operator Review & Threshold Feedback</Typography>
                    <TextField
                      select
                      size="small"
                      label="Classification Decision"
                      value={decision}
                      onChange={(e) => setDecision(e.target.value as any)}
                    >
                      <MenuItem value="true_alert">True Alert</MenuItem>
                      <MenuItem value="false_alarm">False Alarm</MenuItem>
                    </TextField>
                    <TextField
                      size="small"
                      label="Suggested Threshold (optional, 0.05 - 1.0)"
                      type="number"
                      inputProps={{ step: 0.05, min: 0.05, max: 1.0 }}
                      value={suggestedThreshold}
                      onChange={(e) => setSuggestedThreshold(e.target.value)}
                    />
                    <TextField
                      size="small"
                      label="Operator Notes"
                      multiline
                      minRows={2}
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                    />
                    <Button variant="contained" onClick={submitReview}>
                      Save Review Decision
                    </Button>
                  </Box>
                )}

                {selected.feedback_items.length > 0 && (
                  <Box>
                    <Typography variant="subtitle2" gutterBottom>
                      Review History
                    </Typography>
                    {selected.feedback_items.map((fb) => (
                      <Typography key={fb.id} variant="caption" display="block" color="text.secondary">
                        • {fb.decision} {fb.notes ? `— ${fb.notes}` : ""}
                      </Typography>
                    ))}
                  </Box>
                )}
              </CardContent>
            </Card>
          ) : (
            <Card>
              <CardContent>
                <Typography color="text.secondary">Select an incident to inspect clip and review.</Typography>
              </CardContent>
            </Card>
          )}
        </Grid>
      </Grid>
    </Box>
  );
};
