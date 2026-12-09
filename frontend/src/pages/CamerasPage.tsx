import React, { useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Grid,
  MenuItem,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { Add, NetworkCheck } from "@mui/icons-material";
import { api, Camera, extractApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";

const emptyForm = {
  name: "",
  location_group: "North Wing",
  scene_description: "",
  source_type: "upload" as "upload" | "rtsp",
  rtsp_url: "",
  target_fps: 5,
  resolution_width: 640,
  resolution_height: 360,
  anomaly_threshold: 0.65,
  adaptive_threshold_enabled: true,
  min_anomaly_duration_sec: 1.0,
  retention_days: 30,
  roi_text: "",
  is_active: true,
};

export const CamerasPage: React.FC = () => {
  const { hasRole } = useAuth();
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [locationFilter, setLocationFilter] = useState<string>("");
  const [open, setOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState(emptyForm);
  const [error, setError] = useState<string | null>(null);
  const [streamStatus, setStreamStatus] = useState<
    Record<number, { status: string; detail: string; reachable: boolean }>
  >({});
  const [testingId, setTestingId] = useState<number | null>(null);

  const load = async () => {
    const res = await api.get<Camera[]>("/cameras");
    setCameras(res.data);
  };

  useEffect(() => {
    load();
  }, []);

  const locationGroups = Array.from(new Set(cameras.map((c) => c.location_group))).sort();
  const visibleCameras = locationFilter
    ? cameras.filter((c) => c.location_group === locationFilter)
    : cameras;

  const openCreate = () => {
    setEditingId(null);
    setForm(emptyForm);
    setError(null);
    setOpen(true);
  };

  const openEdit = (c: Camera) => {
    setEditingId(c.id);
    setForm({
      name: c.name,
      location_group: c.location_group,
      scene_description: c.scene_description || "",
      source_type: c.source_type,
      rtsp_url: "",
      target_fps: c.target_fps,
      resolution_width: c.resolution_width,
      resolution_height: c.resolution_height,
      anomaly_threshold: c.anomaly_threshold,
      adaptive_threshold_enabled: c.adaptive_threshold_enabled,
      min_anomaly_duration_sec: c.min_anomaly_duration_sec,
      retention_days: c.retention_days,
      roi_text: c.roi_polygons ? JSON.stringify(c.roi_polygons) : "",
      is_active: c.is_active,
    });
    setError(null);
    setOpen(true);
  };

  const handleSave = async () => {
    setError(null);
    try {
      let roi_polygons = null;
      if (form.roi_text.trim()) {
        roi_polygons = JSON.parse(form.roi_text);
      }
      const payload: Record<string, any> = {
        name: form.name.trim(),
        location_group: form.location_group.trim(),
        scene_description: form.scene_description || null,
        source_type: form.source_type,
        target_fps: Number(form.target_fps),
        resolution_width: Number(form.resolution_width),
        resolution_height: Number(form.resolution_height),
        anomaly_threshold: Number(form.anomaly_threshold),
        adaptive_threshold_enabled: form.adaptive_threshold_enabled,
        min_anomaly_duration_sec: Number(form.min_anomaly_duration_sec),
        retention_days: Number(form.retention_days),
        roi_polygons,
        is_active: form.is_active,
      };
      if (form.source_type === "rtsp" && form.rtsp_url.trim()) {
        payload.rtsp_url = form.rtsp_url.trim();
      } else if (!editingId && form.source_type === "rtsp") {
        payload.rtsp_url = form.rtsp_url.trim();
      }
      if (editingId) {
        await api.patch(`/cameras/${editingId}`, payload);
      } else {
        await api.post("/cameras", payload);
      }
      setOpen(false);
      await load();
    } catch (err: any) {
      setError(extractApiError(err, err.message || "Failed to save camera."));
    }
  };

  const toggleActive = async (c: Camera) => {
    await api.patch(`/cameras/${c.id}`, { is_active: !c.is_active });
    await load();
  };

  const handleTestStream = async (c: Camera) => {
    setTestingId(c.id);
    try {
      const res = await api.post<{ status: string; detail: string; reachable: boolean }>(
        `/cameras/${c.id}/test-stream`
      );
      setStreamStatus((prev) => ({ ...prev, [c.id]: res.data }));
    } catch (err: any) {
      setStreamStatus((prev) => ({
        ...prev,
        [c.id]: {
          status: "unreachable",
          reachable: false,
          detail: extractApiError(err, "Stream probe failed."),
        },
      }));
    } finally {
      setTestingId(null);
    }
  };

  return (
    <Box>
      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 3, flexWrap: "wrap", gap: 2 }}>
        <Typography variant="h4">Camera & ROI Configuration</Typography>
        <Box sx={{ display: "flex", gap: 2, alignItems: "center" }}>
          <TextField
            select
            size="small"
            label="Location Group"
            value={locationFilter}
            onChange={(e) => setLocationFilter(e.target.value)}
            sx={{ minWidth: 180 }}
          >
            <MenuItem value="">All Locations</MenuItem>
            {locationGroups.map((lg) => (
              <MenuItem key={lg} value={lg}>
                {lg}
              </MenuItem>
            ))}
          </TextField>
          {hasRole("admin", "operator") && (
            <Button variant="contained" startIcon={<Add />} onClick={openCreate}>
              Add Camera
            </Button>
          )}
        </Box>
      </Box>

      <Card>
        <CardContent>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Name & Scene</TableCell>
                <TableCell>Location Group</TableCell>
                <TableCell>Source</TableCell>
                <TableCell>Resolution / FPS</TableCell>
                <TableCell>Threshold / Min Dur</TableCell>
                <TableCell>ROI</TableCell>
                <TableCell>Status</TableCell>
                {hasRole("admin", "operator") && <TableCell align="right">Actions</TableCell>}
              </TableRow>
            </TableHead>
            <TableBody>
              {visibleCameras.map((c) => {
                const probe = streamStatus[c.id];
                return (
                  <TableRow key={c.id}>
                    <TableCell>
                      <Typography fontWeight={600} variant="body2">
                        {c.name}
                      </Typography>
                      <Typography variant="caption" color="text.secondary">
                        {c.scene_description || "-"}
                      </Typography>
                    </TableCell>
                    <TableCell>{c.location_group}</TableCell>
                    <TableCell>
                      <Chip label={c.source_type.toUpperCase()} size="small" variant="outlined" />
                      {c.rtsp_url_masked && (
                        <Typography variant="caption" color="text.secondary" display="block">
                          {c.rtsp_url_masked}
                        </Typography>
                      )}
                      {probe && (
                        <Typography
                          variant="caption"
                          color={probe.reachable ? "success.main" : "error.main"}
                          display="block"
                        >
                          {probe.status.toUpperCase()}: {probe.detail}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell>
                      {c.resolution_width}x{c.resolution_height} @ {c.target_fps} fps
                    </TableCell>
                    <TableCell>
                      {c.anomaly_threshold.toFixed(2)}{" "}
                      {c.adaptive_threshold_enabled ? "(Adaptive)" : "(Fixed)"} •{" "}
                      {c.min_anomaly_duration_sec}s
                    </TableCell>
                    <TableCell>
                      {c.roi_polygons && c.roi_polygons.length > 0
                        ? `${c.roi_polygons.length} zone(s)`
                        : "Full frame"}
                    </TableCell>
                    <TableCell>
                      <Chip
                        label={c.is_active ? "Enabled" : "Disabled"}
                        size="small"
                        color={c.is_active ? "success" : "default"}
                      />
                    </TableCell>
                    {hasRole("admin", "operator") && (
                      <TableCell align="right">
                        {c.source_type === "rtsp" && (
                          <Button
                            size="small"
                            startIcon={<NetworkCheck />}
                            disabled={testingId === c.id}
                            onClick={() => handleTestStream(c)}
                          >
                            {testingId === c.id ? "Testing..." : "Test Stream"}
                          </Button>
                        )}
                        <Button size="small" onClick={() => openEdit(c)}>
                          Edit
                        </Button>
                        <Button size="small" onClick={() => toggleActive(c)}>
                          {c.is_active ? "Disable" : "Enable"}
                        </Button>
                      </TableCell>
                    )}
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Dialog open={open} onClose={() => setOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>{editingId ? "Edit Camera" : "Add Camera"}</DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: 2 }}>
          {error && <Alert severity="error">{error}</Alert>}
          <TextField
            label="Camera Name"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            required
          />
          <TextField
            label="Location Group"
            value={form.location_group}
            onChange={(e) => setForm({ ...form, location_group: e.target.value })}
          />
          <TextField
            label="Scene Description"
            value={form.scene_description}
            onChange={(e) => setForm({ ...form, scene_description: e.target.value })}
          />
          <Grid container spacing={2}>
            <Grid item xs={6}>
              <TextField
                select
                fullWidth
                label="Source Type"
                value={form.source_type}
                onChange={(e) => setForm({ ...form, source_type: e.target.value as any })}
              >
                <MenuItem value="upload">Uploaded Video</MenuItem>
                <MenuItem value="rtsp">RTSP / ONVIF Stream</MenuItem>
              </TextField>
            </Grid>
            <Grid item xs={6}>
              <TextField
                fullWidth
                type="number"
                label="Target FPS"
                inputProps={{ step: 0.5, min: 0.5, max: 30 }}
                value={form.target_fps}
                onChange={(e) => setForm({ ...form, target_fps: Number(e.target.value) })}
              />
            </Grid>
          </Grid>
          {form.source_type === "rtsp" && (
            <TextField
              label="RTSP / ONVIF Stream URL"
              placeholder="rtsp://user:password@camera-ip:554/stream1"
              helperText={
                editingId
                  ? "Leave blank to keep existing RTSP URL. Credentials are masked in responses."
                  : "Credentials are never returned in API responses or logs."
              }
              value={form.rtsp_url}
              onChange={(e) => setForm({ ...form, rtsp_url: e.target.value })}
            />
          )}
          <Grid container spacing={2}>
            <Grid item xs={4}>
              <TextField
                fullWidth
                type="number"
                label="Width"
                value={form.resolution_width}
                onChange={(e) => setForm({ ...form, resolution_width: Number(e.target.value) })}
              />
            </Grid>
            <Grid item xs={4}>
              <TextField
                fullWidth
                type="number"
                label="Height"
                value={form.resolution_height}
                onChange={(e) => setForm({ ...form, resolution_height: Number(e.target.value) })}
              />
            </Grid>
            <Grid item xs={4}>
              <TextField
                fullWidth
                type="number"
                label="Threshold"
                inputProps={{ step: 0.05, min: 0.05, max: 1 }}
                value={form.anomaly_threshold}
                onChange={(e) => setForm({ ...form, anomaly_threshold: Number(e.target.value) })}
              />
            </Grid>
          </Grid>
          <Grid container spacing={2}>
            <Grid item xs={6}>
              <TextField
                fullWidth
                type="number"
                label="Min Anomaly Duration (sec)"
                inputProps={{ step: 0.2, min: 0, max: 30 }}
                value={form.min_anomaly_duration_sec}
                onChange={(e) =>
                  setForm({ ...form, min_anomaly_duration_sec: Number(e.target.value) })
                }
              />
            </Grid>
            <Grid item xs={6}>
              <TextField
                fullWidth
                type="number"
                label="Retention (days)"
                inputProps={{ min: 1, max: 365 }}
                value={form.retention_days}
                onChange={(e) => setForm({ ...form, retention_days: Number(e.target.value) })}
              />
            </Grid>
          </Grid>
          <TextField
            label="ROI Polygons JSON (optional, normalized [[[x,y],...]])"
            placeholder="[[[0.1,0.2],[0.9,0.2],[0.9,0.9],[0.1,0.9]]]"
            value={form.roi_text}
            onChange={(e) => setForm({ ...form, roi_text: e.target.value })}
          />
          <FormControlLabel
            control={
              <Switch
                checked={form.adaptive_threshold_enabled}
                onChange={(e) =>
                  setForm({ ...form, adaptive_threshold_enabled: e.target.checked })
                }
              />
            }
            label="Enable Per-Camera Adaptive Thresholding"
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="contained" onClick={handleSave}>
            Save
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};
