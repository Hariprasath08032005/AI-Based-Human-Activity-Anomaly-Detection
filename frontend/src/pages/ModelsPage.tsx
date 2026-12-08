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
import { api, ModelVersion } from "../api/client";
import { useAuth } from "../context/AuthContext";

export const ModelsPage: React.FC = () => {
  const { hasRole } = useAuth();
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [name, setName] = useState("ConvAutoencoder");
  const [version, setVersion] = useState("1.0.0");
  const [architecture, setArchitecture] = useState("conv_autoencoder");
  const [dataset, setDataset] = useState("Normal Walkway Footage");
  const [file, setFile] = useState<File | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    const res = await api.get<ModelVersion[]>("/models");
    setModels(res.data);
  };

  useEffect(() => {
    load();
  }, []);

  const handleUpload = async () => {
    if (!file) return;
    setErr(null);
    setMsg(null);
    try {
      const form = new FormData();
      form.append("name", name);
      form.append("version", version);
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
      setErr(e.response?.data?.detail || "Checkpoint upload failed.");
    }
  };

  const activate = async (id: number) => {
    await api.post(`/models/${id}/activate`);
    await load();
  };

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Anomaly Model Management
      </Typography>

      {hasRole("admin") && (
        <Card sx={{ mb: 3 }}>
          <CardContent>
            <Typography variant="h6" gutterBottom>
              Register / Upload Trained Checkpoint (.pt / .onnx)
            </Typography>
            {msg && <Alert severity="success" sx={{ mb: 2 }}>{msg}</Alert>}
            {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
            <Grid container spacing={2} alignItems="center">
              <Grid item xs={12} sm={3}>
                <TextField fullWidth size="small" label="Model Name" value={name} onChange={(e) => setName(e.target.value)} />
              </Grid>
              <Grid item xs={12} sm={2}>
                <TextField fullWidth size="small" label="Version" value={version} onChange={(e) => setVersion(e.target.value)} />
              </Grid>
              <Grid item xs={12} sm={3}>
                <TextField select fullWidth size="small" label="Architecture" value={architecture} onChange={(e) => setArchitecture(e.target.value)}>
                  <MenuItem value="conv_autoencoder">ConvAutoencoder</MenuItem>
                  <MenuItem value="conv_lstm_autoencoder">ConvLSTM Autoencoder</MenuItem>
                  <MenuItem value="future_frame_ae">Future-Frame Predictor</MenuItem>
                </TextField>
              </Grid>
              <Grid item xs={12} sm={4}>
                <TextField fullWidth size="small" label="Training Dataset" value={dataset} onChange={(e) => setDataset(e.target.value)} />
              </Grid>
              <Grid item xs={12}>
                <Button variant="outlined" component="label" sx={{ mr: 2 }}>
                  {file ? file.name : "Choose .pt / .onnx File"}
                  <input type="file" hidden accept=".pt,.pth,.onnx" onChange={(e) => setFile(e.target.files?.[0] || null)} />
                </Button>
                <Button variant="contained" disabled={!file} onClick={handleUpload}>
                  Upload & Activate Model
                </Button>
              </Grid>
            </Grid>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent>
          <Typography variant="h6" gutterBottom>
            Registered Model Versions
          </Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Name / Version</TableCell>
                <TableCell>Architecture</TableCell>
                <TableCell>Training Dataset</TableCell>
                <TableCell>Status</TableCell>
                <TableCell>Evaluation Metrics</TableCell>
                {hasRole("admin") && <TableCell align="right">Actions</TableCell>}
              </TableRow>
            </TableHead>
            <TableBody>
              {models.map((m) => (
                <TableRow key={m.id}>
                  <TableCell>
                    <Typography fontWeight={600} variant="body2">
                      {m.name} ({m.version})
                    </Typography>
                    {m.is_active && <Chip label="ACTIVE" size="small" color="primary" sx={{ mt: 0.5 }} />}
                  </TableCell>
                  <TableCell>{m.architecture}</TableCell>
                  <TableCell>{m.training_dataset || "-"}</TableCell>
                  <TableCell>
                    <Chip
                      label={m.status}
                      size="small"
                      color={m.status === "ready" ? "success" : "warning"}
                    />
                  </TableCell>
                  <TableCell>
                    {m.metrics ? (
                      <Typography variant="caption">
                        AUC: {m.metrics.frame_auc ?? "-"} | EER: {m.metrics.eer ?? "-"} | F1:{" "}
                        {m.metrics.f1_score ?? "-"} | Latency: {m.metrics.avg_inference_latency_ms ?? "-"} ms
                      </Typography>
                    ) : (
                      <Typography variant="caption" color="text.secondary">
                        Not evaluated
                      </Typography>
                    )}
                  </TableCell>
                  {hasRole("admin") && (
                    <TableCell align="right">
                      {!m.is_active && (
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
