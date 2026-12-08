import React, { useEffect, useState } from "react";
import { Box, Card, CardContent, Grid, Typography } from "@mui/material";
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
import { api } from "../api/client";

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
  score_timeline: Array<{
    timestamp_sec: number;
    frame_score: number;
    smoothed_score: number;
    threshold_used: number;
  }>;
  spatial_heatmap_grid: number[][];
  model_metrics: {
    model_name: string;
    version: string;
    status: string;
    metrics: Record<string, any>;
  };
}

export const AnalyticsPage: React.FC = () => {
  const [data, setData] = useState<AnalyticsData | null>(null);

  useEffect(() => {
    api.get<AnalyticsData>("/analytics/overview").then((res) => setData(res.data));
  }, []);

  if (!data) return <Typography>Loading analytics...</Typography>;

  const maxHeat = Math.max(1, ...data.spatial_heatmap_grid.flat());

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Surveillance Analytics & Model Metrics
      </Typography>

      <Grid container spacing={2.5} sx={{ mb: 3 }}>
        <Grid item xs={12} sm={3}>
          <Card>
            <CardContent>
              <Typography variant="caption" color="text.secondary">
                False Alarm Rate (Reviewed)
              </Typography>
              <Typography variant="h4" color="warning.main">
                {data.false_alarm_stats.false_alarm_rate_pct}%
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={3}>
          <Card>
            <CardContent>
              <Typography variant="caption" color="text.secondary">
                True Alerts Confirmed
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
                Active Model Status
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
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      <Grid container spacing={3}>
        <Grid item xs={12} lg={6}>
          <Card>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Anomaly Score Timeline
              </Typography>
              <Line
                data={{
                  labels: data.score_timeline.map((s) => `${s.timestamp_sec.toFixed(1)}s`),
                  datasets: [
                    {
                      label: "Frame Score",
                      data: data.score_timeline.map((s) => s.frame_score),
                      borderColor: "rgba(168, 85, 247, 0.7)",
                      tension: 0.2,
                    },
                    {
                      label: "Smoothed Score",
                      data: data.score_timeline.map((s) => s.smoothed_score),
                      borderColor: "#38bdf8",
                      tension: 0.3,
                    },
                    {
                      label: "Threshold",
                      data: data.score_timeline.map((s) => s.threshold_used),
                      borderColor: "#ef4444",
                      borderDash: [5, 5],
                      pointRadius: 0,
                    },
                  ],
                }}
                options={{ scales: { y: { min: 0, max: 1 } } }}
              />
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} lg={6}>
          <Card>
            <CardContent>
              <Typography variant="h6" gutterBottom>
                Camera-Wise Incident Distribution
              </Typography>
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
    </Box>
  );
};
