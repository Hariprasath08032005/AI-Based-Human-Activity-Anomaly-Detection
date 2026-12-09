import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Divider,
  Grid,
  MenuItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { CheckCircle, Download, HighlightOff } from "@mui/icons-material";
import { api, authUrlWithToken, Camera, extractApiError, Incident } from "../api/client";
import { useAuth } from "../context/AuthContext";

export const IncidentsPage: React.FC = () => {
  const { hasRole } = useAuth();
  const [searchParams] = useSearchParams();
  const initialIncidentId = searchParams.get("incidentId")
    ? Number(searchParams.get("incidentId"))
    : undefined;
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [selected, setSelected] = useState<Incident | null>(null);

  const [filterCamera, setFilterCamera] = useState<string>("");
  const [filterSeverity, setFilterSeverity] = useState<string>("");
  const [filterStatus, setFilterStatus] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [dateFrom, setDateFrom] = useState<string>("");
  const [dateTo, setDateTo] = useState<string>("");

  const [notes, setNotes] = useState("");
  const [suggestedThreshold, setSuggestedThreshold] = useState<string>("");
  const [submittingDecision, setSubmittingDecision] = useState<"true_alert" | "false_alarm" | null>(
    null
  );
  const [retryingClip, setRetryingClip] = useState(false);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);

  const loadIncidents = async (keepSelectedId?: number) => {
    const params: Record<string, string> = {};
    if (filterCamera) params.camera_id = filterCamera;
    if (filterSeverity) params.severity = filterSeverity;
    if (filterStatus) params.status = filterStatus;
    if (searchQuery.trim()) params.search = searchQuery.trim();
    if (dateFrom) params.date_from = new Date(dateFrom).toISOString();
    if (dateTo) params.date_to = new Date(dateTo).toISOString();
    const res = await api.get<Incident[]>("/incidents", { params });
    setIncidents(res.data);
    const targetId = keepSelectedId ?? selected?.id ?? initialIncidentId;
    if (targetId) {
      const updated = res.data.find((i) => i.id === targetId) || res.data[0] || null;
      setSelected(updated);
    } else if (res.data.length > 0) {
      setSelected(res.data[0]);
    } else {
      setSelected(null);
    }
  };

  useEffect(() => {
    api.get<Camera[]>("/cameras").then((r) => setCameras(r.data));
  }, []);

  useEffect(() => {
    loadIncidents(initialIncidentId);
  }, [filterCamera, filterSeverity, filterStatus, searchQuery, dateFrom, dateTo, initialIncidentId]);

  const submitReview = async (decision: "true_alert" | "false_alarm") => {
    if (!selected || submittingDecision) return;
    setFeedbackMsg(null);
    setFeedbackError(null);
    setSubmittingDecision(decision);
    try {
      const res = await api.post<Incident>(`/incidents/${selected.id}/review`, {
        decision,
        notes: notes.trim() || undefined,
        suggested_threshold: suggestedThreshold ? Number(suggestedThreshold) : undefined,
      });
      setNotes("");
      setSuggestedThreshold("");
      setSelected(res.data);
      setFeedbackMsg(
        `Incident #${selected.id} marked as ${
          decision === "true_alert" ? "True Alert" : "False Alarm"
        }.`
      );
      await loadIncidents(selected.id);
    } catch (err: any) {
      setFeedbackError(extractApiError(err, "Failed to save operator feedback."));
    } finally {
      setSubmittingDecision(null);
    }
  };

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Incident Management & Review
      </Typography>

      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
          <TextField
            size="small"
            label="Search (ID, camera, explanation)"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            sx={{ minWidth: 220 }}
          />
          <TextField
            select
            size="small"
            label="Camera"
            value={filterCamera}
            onChange={(e) => setFilterCamera(e.target.value)}
            sx={{ minWidth: 160 }}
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
            sx={{ minWidth: 130 }}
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
            sx={{ minWidth: 140 }}
          >
            <MenuItem value="">All</MenuItem>
            <MenuItem value="unreviewed">Unreviewed</MenuItem>
            <MenuItem value="true_alert">True Alert</MenuItem>
            <MenuItem value="false_alarm">False Alarm</MenuItem>
          </TextField>
          <TextField
            size="small"
            type="datetime-local"
            label="From"
            InputLabelProps={{ shrink: true }}
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
          <TextField
            size="small"
            type="datetime-local"
            label="To"
            InputLabelProps={{ shrink: true }}
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </CardContent>
      </Card>

      {incidents.length > 0 && (
        <Card sx={{ mb: 3 }}>
          <CardContent>
            <Typography variant="subtitle2" gutterBottom>
              Incident Timeline (Chronological)
            </Typography>
            <Stack direction="row" spacing={1} sx={{ overflowX: "auto", pb: 0.5 }}>
              {[...incidents]
                .sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime())
                .map((inc) => (
                  <Chip
                    key={inc.id}
                    clickable
                    onClick={() => {
                      setSelected(inc);
                      setFeedbackMsg(null);
                      setFeedbackError(null);
                    }}
                    color={
                      selected?.id === inc.id
                        ? "primary"
                        : inc.severity === "critical" || inc.severity === "high"
                        ? "error"
                        : "default"
                    }
                    variant={selected?.id === inc.id ? "filled" : "outlined"}
                    label={`#${inc.id} • ${inc.camera_name || `Cam ${inc.camera_id}`} (${inc.start_timestamp_sec.toFixed(1)}s–${inc.end_timestamp_sec.toFixed(1)}s)`}
                  />
                ))}
            </Stack>
          </CardContent>
        </Card>
      )}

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
                      onClick={() => {
                        setSelected(inc);
                        setFeedbackMsg(null);
                        setFeedbackError(null);
                      }}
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
                          color={
                            inc.severity === "critical" || inc.severity === "high"
                              ? "error"
                              : "warning"
                          }
                        />
                      </TableCell>
                      <TableCell>
                        <Chip
                          label={inc.status.replace("_", " ")}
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
                ) : (
                  <Box>
                    {selected.thumbnail_key && (
                      <img
                        src={authUrlWithToken(`/incidents/${selected.id}/thumbnail`)}
                        alt="Incident frame"
                        style={{ width: "100%", borderRadius: 8, marginBottom: 8 }}
                      />
                    )}
                    <Alert
                      severity="warning"
                      action={
                        hasRole("admin", "operator") && (
                          <Button
                            size="small"
                            color="inherit"
                            disabled={retryingClip}
                            onClick={async () => {
                              setRetryingClip(true);
                              setFeedbackError(null);
                              try {
                                const res = await api.post<Incident>(
                                  `/incidents/${selected.id}/retry-clip`
                                );
                                setSelected(res.data);
                                await loadIncidents(selected.id);
                              } catch (err: any) {
                                setFeedbackError(
                                  extractApiError(err, "Clip extraction retry failed.")
                                );
                              } finally {
                                setRetryingClip(false);
                              }
                            }}
                          >
                            {retryingClip ? "Retrying..." : "Retry Clip"}
                          </Button>
                        )
                      }
                    >
                      Incident clip not available.
                    </Alert>
                  </Box>
                )}

                <Typography variant="body2">{selected.explanation}</Typography>

                <Typography variant="caption" color="text.secondary">
                  Peak Score: <strong>{selected.peak_score.toFixed(4)}</strong> • Threshold:{" "}
                  {selected.threshold_used.toFixed(4)} • Window:{" "}
                  {selected.start_timestamp_sec.toFixed(2)}s –{" "}
                  {selected.end_timestamp_sec.toFixed(2)}s
                </Typography>

                <Box sx={{ p: 1.5, borderRadius: 1.5, bgcolor: "rgba(148, 163, 184, 0.06)" }}>
                  <Typography variant="caption" color="text.secondary" display="block">
                    Review Status:{" "}
                    <strong>{selected.status.replace("_", " ").toUpperCase()}</strong>
                  </Typography>
                  {selected.reviewed_at ? (
                    <Typography variant="caption" color="text.secondary" display="block">
                      Reviewed by:{" "}
                      <strong>
                        {selected.reviewed_by_username ||
                          (selected.reviewed_by ? `User #${selected.reviewed_by}` : "Unknown")}
                      </strong>{" "}
                      at {new Date(selected.reviewed_at).toLocaleString()}
                    </Typography>
                  ) : (
                    <Typography variant="caption" color="text.secondary" display="block">
                      Awaiting operator review.
                    </Typography>
                  )}
                </Box>

                {feedbackError && <Alert severity="error">{feedbackError}</Alert>}
                {feedbackMsg && <Alert severity="success">{feedbackMsg}</Alert>}

                {hasRole("admin", "operator") && (
                  <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5, pt: 0.5 }}>
                    <Typography variant="subtitle2">Operator Review & Feedback</Typography>
                    <TextField
                      size="small"
                      label="Suggested Threshold (optional, 0.05 - 1.0)"
                      type="number"
                      inputProps={{ step: 0.05, min: 0.05, max: 1.0 }}
                      value={suggestedThreshold}
                      onChange={(e) => setSuggestedThreshold(e.target.value)}
                      disabled={submittingDecision !== null}
                    />
                    <TextField
                      size="small"
                      label="Operator Notes (optional)"
                      multiline
                      minRows={2}
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      disabled={submittingDecision !== null}
                    />
                    <Stack direction="row" spacing={1.5}>
                      <Button
                        fullWidth
                        variant="contained"
                        color="success"
                        startIcon={<CheckCircle />}
                        disabled={submittingDecision !== null}
                        onClick={() => submitReview("true_alert")}
                      >
                        {submittingDecision === "true_alert" ? "Saving..." : "True Alert"}
                      </Button>
                      <Button
                        fullWidth
                        variant="outlined"
                        color="warning"
                        startIcon={<HighlightOff />}
                        disabled={submittingDecision !== null}
                        onClick={() => submitReview("false_alarm")}
                      >
                        {submittingDecision === "false_alarm" ? "Saving..." : "False Alarm"}
                      </Button>
                    </Stack>
                  </Box>
                )}

                {selected.feedback_items.length > 0 && (
                  <Box>
                    <Divider sx={{ mb: 1.5 }} />
                    <Typography variant="subtitle2" gutterBottom>
                      Saved Feedback History ({selected.feedback_items.length})
                    </Typography>
                    {selected.feedback_items.map((fb) => (
                      <Box
                        key={fb.id}
                        sx={{
                          p: 1,
                          mb: 1,
                          borderRadius: 1,
                          border: "1px solid rgba(148, 163, 184, 0.14)",
                        }}
                      >
                        <Typography variant="caption" fontWeight={600} display="block">
                          {fb.decision === "true_alert" ? "True Alert" : "False Alarm"} •{" "}
                          {fb.reviewer_username || (fb.user_id ? `User #${fb.user_id}` : "User")}{" "}
                          • {new Date(fb.created_at).toLocaleString()}
                        </Typography>
                        {fb.suggested_threshold !== null && fb.suggested_threshold !== undefined && (
                          <Typography variant="caption" color="text.secondary" display="block">
                            Suggested threshold: {fb.suggested_threshold.toFixed(2)}
                          </Typography>
                        )}
                        {fb.notes && (
                          <Typography variant="caption" color="text.secondary" display="block">
                            Notes: {fb.notes}
                          </Typography>
                        )}
                      </Box>
                    ))}
                  </Box>
                )}
              </CardContent>
            </Card>
          ) : (
            <Card>
              <CardContent>
                <Typography color="text.secondary">
                  Select an incident to inspect its clip and submit operator feedback.
                </Typography>
              </CardContent>
            </Card>
          )}
        </Grid>
      </Grid>
    </Box>
  );
};
