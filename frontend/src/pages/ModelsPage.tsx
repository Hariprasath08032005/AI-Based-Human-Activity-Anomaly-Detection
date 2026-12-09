import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  FormControlLabel,
  Grid,
  LinearProgress,
  MenuItem,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { Refresh } from "@mui/icons-material";
import {
  api,
  Camera,
  extractApiError,
  ModelVersion,
  VideoItem,
} from "../api/client";
import { useAuth } from "../context/AuthContext";

export const ModelsPage: React.FC = () => {
  const { hasRole } = useAuth();
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [videos, setVideos] = useState<VideoItem[]>([]);

  // Per-scene normal-only training form
  const [trainCameraId, setTrainCameraId] = useState<number | "">("");
  const [selectedVideoIds, setSelectedVideoIds] = useState<number[]>([]);
  const [trainName, setTrainName] = useState("Scene ConvAutoencoder");
  const [trainVersion, setTrainVersion] = useState("1.0.0");
  const [trainEpochs, setTrainEpochs] = useState(15);
  const [trainingStarting, setTrainingStarting] = useState(false);

  // Manual checkpoint upload form
  const [name, setName] = useState("ConvAutoencoder");
  const [version, setVersion] = useState("1.0.0");
  const [uploadCameraId, setUploadCameraId] = useState<string>("");
  const [architecture, setArchitecture] = useState("conv_autoencoder");
  const [dataset, setDataset] = useState("Normal Walkway Footage");
  const [file, setFile] = useState<File | null>(null);

  const [sceneFilter, setSceneFilter] = useState<string>("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [mRes, cRes, vRes] = await Promise.all([
      api.get<ModelVersion[]>("/models"),
      api.get<Camera[]>("/cameras"),
      api.get<VideoItem[]>("/videos"),
    ]);
    setModels(mRes.data);
    setCameras(cRes.data);
    setVideos(vRes.data);
    setTrainCameraId((prev) => (prev === "" && cRes.data.length > 0 ? cRes.data[0].id : prev));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const anyTraining = models.some((m) => m.status === "training");
  useEffect(() => {
    if (!anyTraining) return;
    const timer = window.setInterval(load, 3000);
    return () => window.clearInterval(timer);
  }, [anyTraining, load]);

  const cameraVideos = videos.filter(
    (v) => trainCameraId !== "" && v.camera_id === Number(trainCameraId) && v.status !== "failed"
  );

  const toggleVideoId = (vidId: number) => {
    setSelectedVideoIds((prev) =>
      prev.includes(vidId) ? prev.filter((x) => x !== vidId) : [...prev, vidId]
    );
  };

  const handleStartTraining = async () => {
    if (trainingStarting || trainCameraId === "") return;
    setErr(null);
    setMsg(null);
    if (selectedVideoIds.length === 0) {
      setErr("Select at least one normal-activity video for this camera/scene.");
      return;
    }
    setTrainingStarting(true);
    try {
      const res = await api.post<ModelVersion>("/models/train", {
        camera_id: Number(trainCameraId),
        video_ids: selectedVideoIds,
        name: trainName.trim(),
        version: trainVersion.trim(),
        epochs: Number(trainEpochs),
        input_size: 64,
      });
      setMsg(
        `Started normal-only training for ${res.data.camera_name || "selected scene"} (Model #${
          res.data.id
        }).`
      );
      setSelectedVideoIds([]);
      await load();
    } catch (e: any) {
      setErr(extractApiError(e, "Failed to start model training."));
    } finally {
      setTrainingStarting(false);
    }
  };

  const handleUpload = async () => {
    if (!file) return;
    setErr(null);
    setMsg(null);
    try {
      const form = new FormData();
      form.append("name", name);
      form.append("version", version);
      if (uploadCameraId) form.append("camera_id", uploadCameraId);
      form.append("architecture", architecture);
      form.append("training_dataset", dataset);
      form.append("activate", "true");
      form.append("file", file);
      await api.post("/models/upload-checkpoint", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setFile(null);
      setMsg("Model checkpoint uploaded and activated.");
      await load();
    } catch (e: any) {
      setErr(extractApiError(e, "Checkpoint upload failed."));
    }
  };

  const activate = async (id: number) => {
    setErr(null);
    try {
      await api.post(`/models/${id}/activate`);
      setMsg(`Activated Model #${id}.`);
      await load();
    } catch (e: any) {
      setErr(extractApiError(e, "Failed to activate model."));
    }
  };

  const visibleModels = sceneFilter
    ? sceneFilter === "global"
      ? models.filter((m) => !m.camera_id)
      : models.filter((m) => String(m.camera_id) === sceneFilter)
    : models;

  return (
    <Box>
      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 3 }}>
        <Typography variant="h4">Anomaly Model Management</Typography>
        <Button size="small" startIcon={<Refresh />} onClick={load}>
          Refresh
        </Button>
      </Box>

      {msg && <Alert severity="success" sx={{ mb: 2 }}>{msg}</Alert>}
      {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
      {anyTraining && (
        <Alert severity="info" sx={{ mb: 2 }}>
          Per-scene normal-behavior training is in progress...
          <LinearProgress sx={{ mt: 1 }} />
        </Alert>
      )}

      {hasRole("admin") && (
        <>
          <Card sx={{ mb: 3 }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Train Per-Scene Model (Normal Footage Only)
              </Typography>
              <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 2 }}>
                Trains a PyTorch ConvAutoencoder (RGB + Farneback optical flow) for the selected
                camera. Videos with unreviewed or confirmed true-alert incidents are blocked.
              </Typography>

              <Grid container spacing={2} sx={{ mb: 2 }}>
                <Grid item xs={12} sm={4}>
                  <TextField
                    select
                    fullWidth
                    size="small"
                    label="Target Camera / Scene"
                    value={trainCameraId}
                    onChange={(e) => {
                      setTrainCameraId(Number(e.target.value));
                      setSelectedVideoIds([]);
                    }}
                  >
                    {cameras.map((c) => (
                      <MenuItem key={c.id} value={c.id}>
                        {c.name} ({c.location_group})
                      </MenuItem>
                    ))}
                  </TextField>
                </Grid>
                <Grid item xs={12} sm={3}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Model Name"
                    value={trainName}
                    onChange={(e) => setTrainName(e.target.value)}
                  />
                </Grid>
                <Grid item xs={12} sm={2}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Version"
                    value={trainVersion}
                    onChange={(e) => setTrainVersion(e.target.value)}
                  />
                </Grid>
                <Grid item xs={12} sm={3}>
                  <TextField
                    fullWidth
                    size="small"
                    type="number"
                    label="Epochs (2-100)"
                    inputProps={{ min: 2, max: 100 }}
                    value={trainEpochs}
                    onChange={(e) => setTrainEpochs(Number(e.target.value))}
                  />
                </Grid>
              </Grid>

              <Typography variant="subtitle2" gutterBottom>
                Select Normal Training Videos for Camera:
              </Typography>
              {cameraVideos.length === 0 ? (
                <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                  No uploaded videos found for this camera. Upload normal footage on Video Upload first.
                </Typography>
              ) : (
                <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1, mb: 2 }}>
                  {cameraVideos.map((v) => (
                    <FormControlLabel
                      key={v.id}
                      control={
                        <Checkbox
                          checked={selectedVideoIds.includes(v.id)}
                          onChange={() => toggleVideoId(v.id)}
                        />
                      }
                      label={`#${v.id} ${v.filename} (${v.duration_sec.toFixed(1)}s)`}
                    />
                  ))}
                </Box>
              )}

              <Button
                variant="contained"
                disabled={trainingStarting || trainCameraId === "" || selectedVideoIds.length === 0}
                onClick={handleStartTraining}
              >
                {trainingStarting ? "Starting Training..." : "Start Normal-Only Training"}
              </Button>
            </CardContent>
          </Card>

          <Card sx={{ mb: 3 }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Register / Upload Pretrained Checkpoint (.pt / .onnx)
              </Typography>
              <Grid container spacing={2} alignItems="center">
                <Grid item xs={12} sm={3}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Model Name"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </Grid>
                <Grid item xs={12} sm={2}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Version"
                    value={version}
                    onChange={(e) => setVersion(e.target.value)}
                  />
                </Grid>
                <Grid item xs={12} sm={2}>
                  <TextField
                    select
                    fullWidth
                    size="small"
                    label="Scene Scope"
                    value={uploadCameraId}
                    onChange={(e) => setUploadCameraId(e.target.value)}
                  >
                    <MenuItem value="">Global (Fallback)</MenuItem>
                    {cameras.map((c) => (
                      <MenuItem key={c.id} value={String(c.id)}>
                        {c.name}
                      </MenuItem>
                    ))}
                  </TextField>
                </Grid>
                <Grid item xs={12} sm={2}>
                  <TextField
                    select
                    fullWidth
                    size="small"
                    label="Architecture"
                    value={architecture}
                    onChange={(e) => setArchitecture(e.target.value)}
                  >
                    <MenuItem value="conv_autoencoder">ConvAutoencoder</MenuItem>
                    <MenuItem value="conv_lstm_autoencoder">ConvLSTM Autoencoder</MenuItem>
                    <MenuItem value="future_frame_ae">Future-Frame Predictor</MenuItem>
                  </TextField>
                </Grid>
                <Grid item xs={12} sm={3}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Training Dataset"
                    value={dataset}
                    onChange={(e) => setDataset(e.target.value)}
                  />
                </Grid>
                <Grid item xs={12}>
                  <Button variant="outlined" component="label" sx={{ mr: 2 }}>
                    {file ? file.name : "Choose .pt / .onnx File"}
                    <input
                      type="file"
                      hidden
                      accept=".pt,.pth,.onnx"
                      onChange={(e) => setFile(e.target.files?.[0] || null)}
                    />
                  </Button>
                  <Button variant="contained" disabled={!file} onClick={handleUpload}>
                    Upload & Activate Model
                  </Button>
                </Grid>
              </Grid>
            </CardContent>
          </Card>
        </>
      )}

      <Card>
        <CardContent>
          <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 2 }}>
            <Typography variant="h6">Registered Model Versions</Typography>
            <TextField
              select
              size="small"
              label="Filter by Scene"
              value={sceneFilter}
              onChange={(e) => setSceneFilter(e.target.value)}
              sx={{ minWidth: 200 }}
            >
              <MenuItem value="">All Scenes</MenuItem>
              <MenuItem value="global">Global (Fallback)</MenuItem>
              {cameras.map((c) => (
                <MenuItem key={c.id} value={String(c.id)}>
                  {c.name}
                </MenuItem>
              ))}
            </TextField>
          </Box>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Name / Version</TableCell>
                <TableCell>Scene / Camera</TableCell>
                <TableCell>Architecture</TableCell>
                <TableCell>Training Data</TableCell>
                <TableCell>Status</TableCell>
                <TableCell>Metrics / Notes</TableCell>
                {hasRole("admin") && <TableCell align="right">Actions</TableCell>}
              </TableRow>
            </TableHead>
            <TableBody>
              {visibleModels.map((m) => (
                <TableRow key={m.id}>
                  <TableCell>
                    <Typography fontWeight={600} variant="body2">
                      {m.name} ({m.version})
                    </Typography>
                    {m.is_active && (
                      <Chip label="ACTIVE" size="small" color="primary" sx={{ mt: 0.5 }} />
                    )}
                  </TableCell>
                  <TableCell>{m.camera_name || "Global"}</TableCell>
                  <TableCell>{m.architecture}</TableCell>
                  <TableCell>{m.training_dataset || "-"}</TableCell>
                  <TableCell>
                    <Chip
                      label={m.status}
                      size="small"
                      color={
                        m.status === "ready"
                          ? "success"
                          : m.status === "failed"
                          ? "error"
                          : "warning"
                      }
                    />
                  </TableCell>
                  <TableCell>
                    {m.metrics ? (
                      <Typography variant="caption" display="block">
                        {m.metrics.frame_auc !== undefined
                          ? `AUC: ${m.metrics.frame_auc} | EER: ${m.metrics.eer} | F1: ${m.metrics.f1_score}`
                          : `Train frames: ${m.metrics.train_frames ?? "-"} | Val MSE: ${
                              m.metrics.best_val_mse ?? "-"
                            }`}
                      </Typography>
                    ) : null}
                    {m.notes && (
                      <Typography variant="caption" color="text.secondary" display="block">
                        {m.notes}
                      </Typography>
                    )}
                  </TableCell>
                  {hasRole("admin") && (
                    <TableCell align="right">
                      {!m.is_active && m.status === "ready" && (
                        <Button size="small" onClick={() => activate(m.id)}>
                          Activate
                        </Button>
                      )}
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </Box>
  );
};
