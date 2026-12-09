import React, { useCallback, useEffect, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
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
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { CloudUpload, Refresh, Visibility } from "@mui/icons-material";
import { api, Camera, extractApiError, VideoItem } from "../api/client";

const SUPPORTED_EXTENSIONS = [".mp4", ".avi"];
const MAX_UPLOAD_SIZE_MB = 500;

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const VideoUploadPage: React.FC = () => {
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [cameraId, setCameraId] = useState<number | "">("");
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadPct, setUploadPct] = useState<number>(0);
  const [processImmediately, setProcessImmediately] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [uploadedVideo, setUploadedVideo] = useState<VideoItem | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [camRes, vidRes] = await Promise.all([
        api.get<Camera[]>("/cameras"),
        api.get<VideoItem[]>("/videos"),
      ]);
      setCameras(camRes.data);
      setVideos(vidRes.data);
      setCameraId((prev) => (prev === "" && camRes.data.length > 0 ? camRes.data[0].id : prev));
      setUploadedVideo((prev) =>
        prev ? vidRes.data.find((v) => v.id === prev.id) || prev : null
      );
    } catch (err: any) {
      setError(extractApiError(err, "Failed to load cameras and video history."));
    }
  }, []);

  useEffect(() => {
    loadData();
    const timer = setInterval(loadData, 3500);
    return () => clearInterval(timer);
  }, [loadData]);

  const handleFileSelect = (chosen: File | null) => {
    setError(null);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    if (!chosen) {
      setFile(null);
      setPreviewUrl(null);
      return;
    }

    const lower = chosen.name.toLowerCase();
    const validExt = SUPPORTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
    if (!validExt) {
      setFile(null);
      setPreviewUrl(null);
      setError("Unsupported file format. Only .mp4 and .avi videos are accepted.");
      return;
    }
    if (chosen.size > MAX_UPLOAD_SIZE_MB * 1024 * 1024) {
      setFile(null);
      setPreviewUrl(null);
      setError(`File exceeds maximum size limit of ${MAX_UPLOAD_SIZE_MB} MB.`);
      return;
    }

    setFile(chosen);
    setPreviewUrl(URL.createObjectURL(chosen));
  };

  const handleUpload = async () => {
    if (uploading) return;
    if (!file) {
      setError("Please select an .mp4 or .avi video file first.");
      return;
    }
    if (!cameraId) {
      setError("Please select a target camera.");
      return;
    }

    setUploading(true);
    setUploadPct(0);
    setError(null);
    setUploadedVideo(null);
    try {
      const form = new FormData();
      form.append("camera_id", String(cameraId));
      form.append("process_immediately", String(processImmediately));
      form.append("file", file);

      const res = await api.post<VideoItem>("/videos/upload", form, {
        headers: { "Content-Type": "multipart/form-data" },
        onUploadProgress: (evt) => {
          if (evt.total && evt.total > 0) {
            setUploadPct(Math.round((evt.loaded * 100) / evt.total));
          }
        },
      });
      setUploadedVideo(res.data);
      handleFileSelect(null);
      await loadData();
    } catch (err: any) {
      setError(extractApiError(err, "Video upload failed."));
    } finally {
      setUploading(false);
    }
  };

  const refreshSingleVideo = async (videoId: number) => {
    try {
      const res = await api.get<VideoItem>(`/videos/${videoId}`);
      setUploadedVideo(res.data);
      await loadData();
    } catch (err: any) {
      setError(extractApiError(err, "Failed to refresh processing status."));
    }
  };

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Video Upload & Processing Pipeline
      </Typography>

      <Grid container spacing={3} sx={{ mb: 4 }}>
        <Grid item xs={12} md={6}>
          <Card>
            <CardContent sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <Typography variant="h6">Upload Surveillance Footage</Typography>
              <Typography variant="caption" color="text.secondary">
                Supported formats: <strong>.mp4, .avi</strong> • Maximum file size:{" "}
                <strong>{MAX_UPLOAD_SIZE_MB} MB</strong>
              </Typography>

              {error && <Alert severity="error">{error}</Alert>}

              {uploadedVideo && (
                <Alert
                  severity={
                    uploadedVideo.status === "completed"
                      ? "success"
                      : uploadedVideo.status === "failed"
                      ? "error"
                      : "info"
                  }
                  action={
                    <Button
                      color="inherit"
                      size="small"
                      startIcon={<Refresh />}
                      onClick={() => refreshSingleVideo(uploadedVideo.id)}
                    >
                      Refresh
                    </Button>
                  }
                >
                  <Typography variant="body2" fontWeight={600}>
                    Video #{uploadedVideo.id} ({uploadedVideo.filename}) — Status:{" "}
                    {uploadedVideo.status.toUpperCase()}
                  </Typography>
                  <Typography variant="caption" display="block">
                    Stage: {uploadedVideo.latest_job?.current_stage || uploadedVideo.status} (
                    {uploadedVideo.latest_job?.progress_pct ?? 0}%)
                  </Typography>
                  {uploadedVideo.status === "completed" && (
                    <Stack direction="row" spacing={1} sx={{ mt: 1, flexWrap: "wrap" }}>
                      <Button
                        size="small"
                        variant="contained"
                        component={RouterLink}
                        to={`/live?videoId=${uploadedVideo.id}`}
                        startIcon={<Visibility />}
                      >
                        Open in Live Monitoring
                      </Button>
                      <Button size="small" variant="outlined" component={RouterLink} to="/incidents">
                        Incidents
                      </Button>
                      <Button size="small" variant="outlined" component={RouterLink} to="/analytics">
                        Analytics
                      </Button>
                    </Stack>
                  )}
                </Alert>
              )}

              <TextField
                select
                label="Target Camera / Scene"
                value={cameraId}
                onChange={(e) => setCameraId(Number(e.target.value))}
                fullWidth
              >
                {cameras.map((c) => (
                  <MenuItem key={c.id} value={c.id}>
                    {c.name} ({c.location_group})
                  </MenuItem>
                ))}
              </TextField>

              <Box
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const dropped = e.dataTransfer.files?.[0];
                  if (dropped) handleFileSelect(dropped);
                }}
                sx={{
                  border: "2px dashed rgba(56, 189, 248, 0.45)",
                  borderRadius: 2,
                  p: 4,
                  textAlign: "center",
                  bgcolor: "rgba(56, 189, 248, 0.04)",
                }}
              >
                <CloudUpload color="primary" sx={{ fontSize: 44, mb: 1 }} />
                <Typography variant="body1" fontWeight={600}>
                  {file ? file.name : "Drag & drop MP4 or AVI here"}
                </Typography>
                {file && (
                  <Typography variant="caption" color="primary.light" display="block" sx={{ mb: 0.5 }}>
                    Selected size: {formatBytes(file.size)}
                  </Typography>
                )}
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 2 }}>
                  Pipeline: Upload → Frame Extraction → YOLOv8 → ByteTrack → Autoencoder Scoring → Incidents
                </Typography>
                <Button variant="outlined" component="label" disabled={uploading}>
                  Browse Video File
                  <input
                    type="file"
                    hidden
                    accept=".mp4,.avi,video/mp4,video/x-msvideo"
                    onChange={(e) => handleFileSelect(e.target.files?.[0] || null)}
                  />
                </Button>
              </Box>

              {uploading && (
                <Box>
                  <LinearProgress variant="determinate" value={uploadPct} sx={{ mb: 0.5 }} />
                  <Typography variant="caption" color="text.secondary">
                    Uploading to server... {uploadPct}%
                  </Typography>
                </Box>
              )}

              <Box>
                <FormControlLabel
                  control={
                    <Checkbox
                      checked={processImmediately}
                      onChange={(e) => setProcessImmediately(e.target.checked)}
                      disabled={uploading}
                    />
                  }
                  label="Run anomaly detection immediately after upload"
                />
                <Typography variant="caption" color="text.secondary" display="block" sx={{ ml: 4 }}>
                  Uncheck this to upload footage without running anomaly detection. This can be used
                  when preparing training footage.
                </Typography>
              </Box>

              <Button
                variant="contained"
                size="large"
                disabled={!file || !cameraId || uploading}
                onClick={handleUpload}
              >
                {uploading
                  ? `Uploading (${uploadPct}%)...`
                  : processImmediately
                  ? "Upload & Run Anomaly Detection"
                  : "Upload Video (Skip Detection)"}
              </Button>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={6}>
          <Card sx={{ height: "100%" }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Local Preview
              </Typography>
              {previewUrl ? (
                <video
                  src={previewUrl}
                  controls
                  style={{ width: "100%", maxHeight: 300, borderRadius: 8, background: "#000" }}
                />
              ) : (
                <Typography variant="body2" color="text.secondary" sx={{ py: 10, textAlign: "center" }}>
                  Select a video file to preview frames before upload.
                </Typography>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      <Card>
        <CardContent>
          <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 1.5 }}>
            <Typography variant="h6">Processing Queue & Video History</Typography>
            <Button size="small" startIcon={<Refresh />} onClick={loadData}>
              Refresh Status
            </Button>
          </Box>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>ID</TableCell>
                <TableCell>Filename</TableCell>
                <TableCell>Metadata</TableCell>
                <TableCell>Status</TableCell>
                <TableCell>Inference Mode</TableCell>
                <TableCell>Progress</TableCell>
                <TableCell align="right">Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {videos.map((v) => (
                <TableRow key={v.id}>
                  <TableCell>#{v.id}</TableCell>
                  <TableCell>{v.filename}</TableCell>
                  <TableCell>
                    {v.width}x{v.height} • {v.duration_sec.toFixed(1)}s • {v.fps.toFixed(1)} fps
                  </TableCell>
                  <TableCell>
                    <Chip
                      label={v.status}
                      size="small"
                      color={
                        v.status === "completed"
                          ? "success"
                          : v.status === "failed"
                          ? "error"
                          : "info"
                      }
                    />
                  </TableCell>
                  <TableCell>
                    {v.latest_job?.inference_mode ? (
                      <Chip label={v.latest_job.inference_mode} size="small" variant="outlined" />
                    ) : (
                      "-"
                    )}
                  </TableCell>
                  <TableCell sx={{ minWidth: 180 }}>
                    <LinearProgress
                      variant="determinate"
                      value={v.latest_job?.progress_pct || 0}
                      sx={{ mb: 0.5 }}
                    />
                    <Typography variant="caption" color="text.secondary">
                      {v.latest_job?.current_stage || v.status} ({v.latest_job?.progress_pct || 0}%)
                    </Typography>
                    {v.error_message && (
                      <Typography variant="caption" color="error.main" display="block">
                        {v.error_message}
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell align="right">
                    {v.status === "completed" && (
                      <Button
                        size="small"
                        component={RouterLink}
                        to={`/live?videoId=${v.id}`}
                        startIcon={<Visibility />}
                      >
                        Live Monitor
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </Box>
  );
};
