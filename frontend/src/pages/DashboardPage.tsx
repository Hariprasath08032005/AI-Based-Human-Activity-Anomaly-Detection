import React, { useEffect, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Dialog,
  DialogContent,
  DialogTitle,
  Grid,
  List,
  ListItem,
  ListItemText,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { Line } from "react-chartjs-2";
import {
  CategoryScale,
  Chart as ChartJS,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Title,
  Tooltip,
} from "chart.js";
import { AnomalyDetection, api, Camera, VideoItem } from "../api/client";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip, Legend);

interface DashboardData {
  total_cameras: number;
  active_cameras: number;
  videos_processed: number;
  total_incidents: number;
  unreviewed_incidents: number;
  true_alerts: number;
  false_alarms: number;
  active_model_status: string;
  recent_alerts: Array<{
    id: number;
    incident_id: number;
    severity: string;
    title: string;
    message: string;
    is_acknowledged: boolean;
    created_at: string;
  }>;
  anomaly_trends: Array<{
    label: string;
    frame_score: number;
    smoothed_score: number;
    threshold: number;
  }>;
}

export const DashboardPage: React.FC = () => {
  const [data, setData] = useState<DashboardData | null>(null);
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [cameras, setCameras] = useState<Record<number, Camera>>({});
  const [selectedVideo, setSelectedVideo] = useState<VideoItem | null>(null);
  const [detections, setDetections] = useState<AnomalyDetection[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const [dashRes, vidRes, camRes] = await Promise.all([
          api.get<DashboardData>("/analytics/dashboard"),
          api.get<VideoItem[]>("/videos"),
          api.get<Camera[]>("/cameras"),
        ]);
        setData(dashRes.data);
        setVideos(vidRes.data);
        const camMap: Record<number, Camera> = {};
        for (const c of camRes.data) camMap[c.id] = c;
        setCameras(camMap);
      } catch (err: any) {
        setError(err.response?.data?.detail || "Failed to load dashboard summary.");
      }
    };
    load();
  }, []);

  const inspectVideoDetections = async (video: VideoItem) => {
    setSelectedVideo(video);
    const res = await api.get<AnomalyDetection[]>(`/videos/${video.id}/detections`);
    setDetections(res.data);
  };

  if (error) return <Alert severity="error">{error}</Alert>;
  if (!data) return <Typography>Loading dashboard...</Typography>;

  const kpis = [
    { label: "Total Cameras", value: data.total_cameras, color: "#38bdf8" },
    { label: "Active Cameras", value: data.active_cameras, color: "#22c55e" },
    { label: "Videos Processed", value: data.videos_processed, color: "#a855f7" },
    { label: "Total Incidents", value: data.total_incidents, color: "#f59e0b" },
    { label: "Unreviewed Incidents", value: data.unreviewed_incidents, color: "#ef4444" },
  ];

  const chartData = {
    labels: data.anomaly_trends.map((d) => d.label),
    datasets: [
      {
        label: "Smoothed Score",
        data: data.anomaly_trends.map((d) => d.smoothed_score),
        borderColor: "#38bdf8",
        backgroundColor: "rgba(56, 189, 248, 0.2)",
        tension: 0.3,
      },
      {
        label: "Threshold",
        data: data.anomaly_trends.map((d) => d.threshold),
        borderColor: "#ef4444",
        borderDash: [6, 4],
        pointRadius: 0,
      },
    ],
  };

  return (
    <Box>
      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 3, flexWrap: "wrap", gap: 1 }}>
        <Typography variant="h4">Security Operations Overview</Typography>
        <Chip
          label={`Active Model: ${data.active_model_status.toUpperCase()}`}
          color={data.active_model_status === "ready" ? "success" : "warning"}
          variant="outlined"
        />
      </Box>

      {data.active_model_status !== "ready" && (
        <Alert severity="info" sx={{ mb: 3 }}>
          No trained autoencoder checkpoint is currently active (status:{" "}
          <strong>{data.active_model_status}</strong>). Uploaded videos run in clearly labeled{" "}
          <strong>Demo Mode</strong> using real YOLOv8/OpenCV detection, ByteTrack tracking, and
          Farneback optical flow energy until you register a trained checkpoint.
        </Alert>
      )}

      <Grid container spacing={2.5} sx={{ mb: 3 }}>
        {kpis.map((kpi) => (
          <Grid item xs={12} sm={6} md={2.4} key={kpi.label}>
            <Card>
              <CardContent>
                <Typography variant="caption" color="text.secondary">
                  {kpi.label}
                </Typography>
                <Typography variant="h4" sx={{ mt: 1, color: kpi.color }}>
                  {kpi.value}
                </Typography>
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>

      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid item xs={12} lg={8}>
          <Card sx={{ height: "100%" }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Recent Anomaly Score Trend
              </Typography>
              {data.anomaly_trends.length === 0 ? (
                <Typography variant="body2" color="text.secondary" sx={{ py: 6, textAlign: "center" }}>
                  Upload and process a video to observe real frame-level anomaly scores.
                </Typography>
              ) : (
                <Line
                  data={chartData}
                  options={{
                    responsive: true,
                    scales: { y: { min: 0, max: 1 } },
                  }}
                />
              )}
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} lg={4}>
          <Card sx={{ height: "100%" }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Recent Alerts
              </Typography>
              {data.recent_alerts.length === 0 ? (
                <Typography variant="body2" color="text.secondary">
                  No alerts triggered yet.
                </Typography>
              ) : (
                <List dense>
                  {data.recent_alerts.map((a) => (
                    <ListItem
                      key={a.id}
                      divider
                      secondaryAction={
                        <Button
                          size="small"
                          component={RouterLink}
                          to={`/incidents?incidentId=${a.incident_id}`}
                        >
                          View
                        </Button>
                      }
                    >
                      <ListItemText
                        primary={
                          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                            <Chip
                              label={a.severity}
                              size="small"
                              color={a.severity === "critical" || a.severity === "high" ? "error" : "warning"}
                            />
                            <Typography variant="body2" fontWeight={600}>
                              {a.title}
                            </Typography>
                          </Box>
                        }
                        secondary={`${a.message} • ${new Date(a.created_at).toLocaleString()}`}
                      />
                    </ListItem>
                  ))}
                </List>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      <Card>
        <CardContent>
          <Typography variant="h6" gutterBottom>
            Actual Uploaded Video Processing Results
          </Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Video</TableCell>
                <TableCell>Camera</TableCell>
                <TableCell>Frames / Duration</TableCell>
                <TableCell>Detector / Mode</TableCell>
                <TableCell>Tracked People</TableCell>
                <TableCell>Avg Latency</TableCell>
                <TableCell>Status</TableCell>
                <TableCell align="right">Details</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {videos.map((v) => (
                <TableRow key={v.id}>
                  <TableCell>{v.filename}</TableCell>
                  <TableCell>{cameras[v.camera_id]?.name || `Camera #${v.camera_id}`}</TableCell>
                  <TableCell>
                    {v.frame_count} frames ({v.duration_sec.toFixed(1)}s @ {v.fps.toFixed(1)} fps)
                  </TableCell>
                  <TableCell>
                    {v.metadata_json?.detector_backend || "-"} /{" "}
                    {v.latest_job?.inference_mode || "-"}
                  </TableCell>
                  <TableCell>
                    {v.metadata_json?.unique_track_ids !== undefined
                      ? `${v.metadata_json.unique_track_ids} tracks (${v.metadata_json.total_person_detections} detections)`
                      : "-"}
                  </TableCell>
                  <TableCell>
                    {v.latest_job?.avg_latency_ms ? `${v.latest_job.avg_latency_ms} ms` : "-"}
                  </TableCell>
                  <TableCell>
                    <Chip
                      label={v.status}
                      size="small"
                      color={v.status === "completed" ? "success" : v.status === "failed" ? "error" : "info"}
                    />
                  </TableCell>
                  <TableCell align="right">
                    {v.status === "completed" && (
                      <Button size="small" onClick={() => inspectVideoDetections(v)}>
                        Inspect Frames
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
              {videos.length === 0 && (
                <TableRow>
                  <TableCell colSpan={8} align="center">
                    No videos uploaded yet. Go to Video Upload to process MP4/AVI footage.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Dialog
        open={Boolean(selectedVideo)}
        onClose={() => setSelectedVideo(null)}
        maxWidth="md"
        fullWidth
      >
        <DialogTitle>
          Frame Detections & ByteTrack Results — {selectedVideo?.filename}
        </DialogTitle>
        <DialogContent>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Frame</TableCell>
                <TableCell>Timestamp</TableCell>
                <TableCell>People</TableCell>
                <TableCell>Track IDs & Speed</TableCell>
                <TableCell>Score / Threshold</TableCell>
                <TableCell>Flag</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {detections.map((d) => (
                <TableRow key={d.id}>
                  <TableCell>#{d.frame_index}</TableCell>
                  <TableCell>{d.timestamp_sec.toFixed(2)}s</TableCell>
                  <TableCell>{d.person_count}</TableCell>
                  <TableCell>
                    {d.detections_json && d.detections_json.length > 0
                      ? d.detections_json
                          .map(
                            (p) =>
                              `ID ${p.track_id} (${p.speed_px_per_sec.toFixed(0)} px/s)`
                          )
                          .join(", ")
                      : "-"}
                  </TableCell>
                  <TableCell>
                    {d.smoothed_score.toFixed(3)} / {d.threshold_used.toFixed(3)}
                  </TableCell>
                  <TableCell>
                    <Chip
                      label={d.is_anomaly ? "ANOMALY" : "NORMAL"}
                      size="small"
                      color={d.is_anomaly ? "error" : "success"}
                    />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </DialogContent>
      </Dialog>
    </Box>
  );
};
