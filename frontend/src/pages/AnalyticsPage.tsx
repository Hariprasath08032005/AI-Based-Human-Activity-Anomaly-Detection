import React, { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Grid,
  MenuItem,
  TextField,
  Typography,
} from "@mui/material";
import { Bar, Line } from "react-chartjs-2";
import {
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Title,
  Tooltip,
} from "chart.js";
import { api, Camera, extractApiError, VideoItem } from "../api/client";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend
);

interface ScoreTimelinePoint {
  timestamp_sec: number;
  frame_index?: number;
  video_id: number;
  video_filename?: string;
  camera_id?: number;
  frame_score: number;
  smoothed_score: number;
  threshold_used: number;
  is_anomaly?: boolean;
  person_count?: number;
}

interface AnalyticsData {
  camera_distribution: Array<{
    camera_id: number;
    camera_name: string;
    total: number;
    true_alerts: number;
    false_alarms: number;
    unreviewed: number;
  }>;
  peak_hours: Array<{ hour: string; incidents: number }>;
  false_alarm_stats: {
    total_incidents: number;
    reviewed: number;
    true_alerts: number;
    false_alarms: number;
    false_alarm_rate_pct: number;
  };
  score_timeline: ScoreTimelinePoint[];
  spatial_heatmap_grid: number[][];
  model_metrics: {
    model_name: string;
    version: string;
    status: string;
    scope?: string;
    metrics: Record<string, any>;
  };
}

export const AnalyticsPage: React.FC = () => {
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [selectedCameraId, setSelectedCameraId] = useState<string>("");
  const [selectedVideoId, setSelectedVideoId] = useState<string>("");
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.get<Camera[]>("/cameras"), api.get<VideoItem[]>("/videos")])
      .then(([camRes, vidRes]) => {
        setCameras(camRes.data);
        setVideos(vidRes.data);
      })
      .catch((err) => {
        setError(extractApiError(err, "Failed to load cameras and videos for filtering."));
      });
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    const params: Record<string, string> = {};
    if (selectedCameraId) params.camera_id = selectedCameraId;
    if (selectedVideoId) params.video_id = selectedVideoId;

    api
      .get<AnalyticsData>("/analytics/overview", { params })
      .then((res) => {
        if (active) setData(res.data);
      })
      .catch((err) => {
        if (active) setError(extractApiError(err, "Failed to load analytics data."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [selectedCameraId, selectedVideoId]);

  const filteredVideos = useMemo(() => {
    if (!selectedCameraId) return videos;
    return videos.filter((v) => v.camera_id === Number(selectedCameraId));
  }, [videos, selectedCameraId]);

  const handleCameraChange = (newCamId: string) => {
    setSelectedCameraId(newCamId);
    setSelectedVideoId("");
  };

  // Build discontinuous timeline series: insert null gaps when video_id changes so
  // points from separate videos are NEVER connected into one continuous line.
  const timelineChart = useMemo(() => {
    const pts = data?.score_timeline || [];
    const labels: string[] = [];
    const frameSeries: Array<number | null> = [];
    const smoothedSeries: Array<number | null> = [];
    const thresholdSeries: Array<number | null> = [];
    const distinctVideos = new Set(pts.map((p) => p.video_id));
    const multiVideo = distinctVideos.size > 1;

    for (let i = 0; i < pts.length; i++) {
      const curr = pts[i];
      if (i > 0 && pts[i - 1].video_id !== curr.video_id) {
        labels.push("—");
        frameSeries.push(null);
        smoothedSeries.push(null);
        thresholdSeries.push(null);
      }
      labels.push(
        multiVideo
          ? `#${curr.video_id} (${curr.timestamp_sec.toFixed(1)}s)`
          : `${curr.timestamp_sec.toFixed(1)}s`
      );
      frameSeries.push(curr.frame_score);
      smoothedSeries.push(curr.smoothed_score);
      thresholdSeries.push(curr.threshold_used);
    }

    return {
      labels,
      multiVideo,
      datasets: [
        {
          label: "Frame Score",
          data: frameSeries,
          borderColor: "rgba(168, 85, 247, 0.7)",
          tension: 0.2,
          spanGaps: false,
        },
        {
          label: "Smoothed Score",
          data: smoothedSeries,
          borderColor: "#38bdf8",
          tension: 0.3,
          spanGaps: false,
        },
        {
          label: "Threshold",
          data: thresholdSeries,
          borderColor: "#ef4444",
          borderDash: [5, 5],
          pointRadius: 0,
          spanGaps: false,
        },
      ],
    };
  }, [data?.score_timeline]);

  const scopeLabel = selectedVideoId
    ? `Video #${selectedVideoId}`
    : selectedCameraId
    ? cameras.find((c) => c.id === Number(selectedCameraId))?.name || `Camera #${selectedCameraId}`
    : "All Cameras & Videos";

  const maxHeat = Math.max(1, ...(data?.spatial_heatmap_grid.flat() || [0]));

  return (
    <Box>
      <Box
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          mb: 3,
          flexWrap: "wrap",
          gap: 2,
        }}
      >
        <Box>
          <Typography variant="h4">Surveillance Analytics & Model Metrics</Typography>
          <Chip label={`Scope: ${scopeLabel}`} size="small" color="primary" variant="outlined" sx={{ mt: 0.5 }} />
        </Box>

        <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
          <TextField
            select
            size="small"
            label="Camera"
            value={selectedCameraId}
            onChange={(e) => handleCameraChange(e.target.value)}
            sx={{ minWidth: 210 }}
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
            label="Video"
            value={selectedVideoId}
            onChange={(e) => setSelectedVideoId(e.target.value)}
            sx={{ minWidth: 230 }}
          >
            <MenuItem value="">All Videos</MenuItem>
            {filteredVideos.map((v) => (
              <MenuItem key={v.id} value={String(v.id)}>
                #{v.id} — {v.filename}
              </MenuItem>
            ))}
          </TextField>
        </Box>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {error}
        </Alert>
      )}

      {loading && !data ? (
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, py: 4 }}>
          <CircularProgress size={22} />
          <Typography>Loading analytics...</Typography>
        </Box>
      ) : data ? (
        <>
          <Grid container spacing={2.5} sx={{ mb: 3 }}>
            <Grid item xs={12} sm={3}>
              <Card>
                <CardContent>
                  <Typography variant="caption" color="text.secondary">
                    False Alarm Rate (Reviewed • {scopeLabel})
                  </Typography>
                  <Typography variant="h4" color="warning.main">
                    {data.false_alarm_stats.false_alarm_rate_pct}%
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    {data.false_alarm_stats.reviewed} reviewed / {data.false_alarm_stats.total_incidents} incidents
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={12} sm={3}>
              <Card>
                <CardContent>
                  <Typography variant="caption" color="text.secondary">
                    True Alerts Confirmed ({scopeLabel})
                  </Typography>
                  <Typography variant="h4" color="success.main">
                    {data.false_alarm_stats.true_alerts}
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={12} sm={3}>
              <Card>
                <CardContent>
                  <Typography variant="caption" color="text.secondary">
                    Active Model ({data.model_metrics.scope === "camera" ? "Scene Model" : "Global"})
                  </Typography>
                  <Typography variant="h5" color="primary.main" sx={{ mt: 0.5 }}>
                    {data.model_metrics.status.toUpperCase()}
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    {data.model_metrics.model_name} ({data.model_metrics.version})
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
            <Grid item xs={12} sm={3}>
              <Card>
                <CardContent>
                  <Typography variant="caption" color="text.secondary">
                    Evaluated Frame AUC / EER
                  </Typography>
                  <Typography variant="h5" sx={{ mt: 0.5 }}>
                    {data.model_metrics.metrics?.frame_auc ?? "N/A"} /{" "}
                    {data.model_metrics.metrics?.eer ?? "N/A"}
                  </Typography>
                  {data.model_metrics.metrics?.best_val_mse !== undefined && (
                    <Typography variant="caption" color="text.secondary">
                      Val MSE: {data.model_metrics.metrics.best_val_mse}
                    </Typography>
                  )}
                </CardContent>
              </Card>
            </Grid>
          </Grid>

          <Grid container spacing={3}>
            <Grid item xs={12} lg={6}>
              <Card>
                <CardContent>
                  <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 1 }}>
                    <Typography variant="h6">Anomaly Score Timeline</Typography>
                    {timelineChart.multiVideo && (
                      <Chip label="Gaps separate distinct videos" size="small" variant="outlined" />
                    )}
                  </Box>
                  {data.score_timeline.length === 0 ? (
                    <Typography variant="body2" color="text.secondary" sx={{ py: 6, textAlign: "center" }}>
                      No anomaly score detections recorded for the selected scope.
                    </Typography>
                  ) : (
                    <Line
                      data={{
                        labels: timelineChart.labels,
                        datasets: timelineChart.datasets,
                      }}
                      options={{
                        spanGaps: false,
                        scales: { y: { min: 0, max: 1 } },
                      }}
                    />
                  )}
                </CardContent>
              </Card>
            </Grid>

            <Grid item xs={12} lg={6}>
              <Card>
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    Camera-Wise Incident Distribution
                  </Typography>
                  {data.camera_distribution.length === 0 ? (
                    <Typography variant="body2" color="text.secondary" sx={{ py: 6, textAlign: "center" }}>
                      No cameras in selected scope.
                    </Typography>
                  ) : (
                    <Bar
                      data={{
                        labels: data.camera_distribution.map((c) => c.camera_name),
                        datasets: [
                          {
                            label: "True Alerts",
                            data: data.camera_distribution.map((c) => c.true_alerts),
                            backgroundColor: "#22c55e",
                          },
                          {
                            label: "False Alarms",
                            data: data.camera_distribution.map((c) => c.false_alarms),
                            backgroundColor: "#f59e0b",
                          },
                          {
                            label: "Unreviewed",
                            data: data.camera_distribution.map((c) => c.unreviewed),
                            backgroundColor: "#38bdf8",
                          },
                        ],
                      }}
                    />
                  )}
                </CardContent>
              </Card>
            </Grid>

            <Grid item xs={12} lg={6}>
              <Card>
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    Peak-Hour Incident Distribution (UTC)
                  </Typography>
                  <Bar
                    data={{
                      labels: data.peak_hours.map((p) => p.hour),
                      datasets: [
                        {
                          label: "Incidents",
                          data: data.peak_hours.map((p) => p.incidents),
                          backgroundColor: "#a855f7",
                        },
                      ],
                    }}
                  />
                </CardContent>
              </Card>
            </Grid>

            <Grid item xs={12} lg={6}>
              <Card>
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    Spatial Anomaly Occurrence Heatmap (12×8 Scene Grid)
                  </Typography>
                  {data.false_alarm_stats.total_incidents === 0 && (
                    <Typography variant="caption" color="text.secondary" display="block">
                      No incidents recorded in this scope; grid is empty.
                    </Typography>
                  )}
                  <Box
                    sx={{
                      display: "grid",
                      gridTemplateColumns: "repeat(12, 1fr)",
                      gap: 0.5,
                      mt: 2,
                    }}
                  >
                    {data.spatial_heatmap_grid.flatMap((row, ry) =>
                      row.map((val, rx) => {
                        const intensity = val / maxHeat;
                        return (
                          <Box
                            key={`${ry}-${rx}`}
                            title={`Cell (${rx}, ${ry}): ${val} incidents`}
                            sx={{
                              aspectRatio: "1",
                              borderRadius: 0.75,
                              bgcolor:
                                val === 0
                                  ? "rgba(148, 163, 184, 0.08)"
                                  : `rgba(239, 68, 68, ${0.25 + 0.75 * intensity})`,
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              fontSize: 10,
                              color: "text.secondary",
                            }}
                          >
                            {val > 0 ? val : ""}
                          </Box>
                        );
                      })
                    )}
                  </Box>
                </CardContent>
              </Card>
            </Grid>
          </Grid>
        </>
      ) : null}
    </Box>
  );
};
