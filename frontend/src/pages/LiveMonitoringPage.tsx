import React, { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Grid,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { Layers, Pause, PlayArrow, Replay } from "@mui/icons-material";
import {
  AnomalyDetection,
  api,
  authUrlWithToken,
  Camera,
  extractApiError,
  VideoItem,
} from "../api/client";

const CameraMonitorTile: React.FC<{
  camera: Camera;
  videos: VideoItem[];
  preferredVideoId?: number | null;
}> = ({ camera, videos, preferredVideoId }) => {
  const camVideos = videos.filter((v) => v.camera_id === camera.id && v.status === "completed");
  const [selectedVideoId, setSelectedVideoId] = useState<number | "">(
    (preferredVideoId && camVideos.some((v) => v.id === preferredVideoId)
      ? preferredVideoId
      : camVideos[0]?.id) || ""
  );
  const [detections, setDetections] = useState<AnomalyDetection[]>([]);
  const [currentFrameInfo, setCurrentFrameInfo] = useState<AnomalyDetection | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [showOverlays, setShowOverlays] = useState(true);
  const [videoError, setVideoError] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    if (preferredVideoId && camVideos.some((v) => v.id === preferredVideoId)) {
      setSelectedVideoId(preferredVideoId);
    } else if (!selectedVideoId && camVideos.length > 0) {
      setSelectedVideoId(camVideos[0].id);
    }
  }, [camVideos, preferredVideoId, selectedVideoId]);

  useEffect(() => {
    setVideoError(null);
    setIsPlaying(false);
    setCurrentFrameInfo(null);
    if (!selectedVideoId) {
      setDetections([]);
      return;
    }
    api
      .get<AnomalyDetection[]>(`/videos/${selectedVideoId}/detections`)
      .then((res) => setDetections(res.data))
      .catch(() => setDetections([]));
  }, [selectedVideoId]);

  const drawOverlay = useCallback(() => {
    const vid = videoRef.current;
    const canvas = canvasRef.current;
    if (!vid || !canvas) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    canvas.width = vid.clientWidth;
    canvas.height = vid.clientHeight;
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    if (!showOverlays || detections.length === 0) return;

    const t = vid.currentTime;
    let closest = detections[0];
    let minDiff = Math.abs(closest.timestamp_sec - t);
    for (const d of detections) {
      const diff = Math.abs(d.timestamp_sec - t);
      if (diff < minDiff) {
        minDiff = diff;
        closest = d;
      }
    }
    setCurrentFrameInfo(closest);

    const scaleX = canvas.width / Math.max(camera.resolution_width, 1);
    const scaleY = canvas.height / Math.max(camera.resolution_height, 1);

    if (closest.detections_json) {
      for (const person of closest.detections_json) {
        const [x1, y1, x2, y2] = person.bbox;
        const bx = x1 * scaleX;
        const by = y1 * scaleY;
        const bw = (x2 - x1) * scaleX;
        const bh = (y2 - y1) * scaleY;
        const isHigh = person.object_anomaly_score >= closest.threshold_used;

        ctx.strokeStyle = isHigh ? "#ef4444" : "#22c55e";
        ctx.lineWidth = 2;
        ctx.strokeRect(bx, by, bw, bh);

        ctx.fillStyle = isHigh ? "rgba(239, 68, 68, 0.85)" : "rgba(34, 197, 94, 0.85)";
        ctx.font = "11px Inter, sans-serif";
        ctx.fillText(
          `ID:${person.track_id} (${person.object_anomaly_score.toFixed(2)})`,
          bx,
          Math.max(12, by - 4)
        );
      }
    }
  }, [camera.resolution_height, camera.resolution_width, detections, showOverlays]);

  useEffect(() => {
    drawOverlay();
  }, [drawOverlay]);

  const handleTogglePlay = async () => {
    const vid = videoRef.current;
    if (!vid) return;
    setVideoError(null);
    if (vid.paused) {
      try {
        await vid.play();
      } catch (err: any) {
        setVideoError(err?.message || "Unable to start video playback.");
      }
    } else {
      vid.pause();
    }
  };

  const handleRestart = async () => {
    const vid = videoRef.current;
    if (!vid) return;
    setVideoError(null);
    vid.currentTime = 0;
    try {
      await vid.play();
    } catch (err: any) {
      setVideoError(err?.message || "Unable to restart video playback.");
    }
  };

  return (
    <Card>
      <CardContent>
        <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 1.5 }}>
          <Box>
            <Typography variant="subtitle1" fontWeight={700}>
              {camera.name}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {camera.location_group} • Source: {camera.source_type.toUpperCase()}
            </Typography>
          </Box>
          <Chip
            label={camera.is_active ? "ACTIVE" : "DISABLED"}
            size="small"
            color={camera.is_active ? "success" : "default"}
          />
        </Box>

        {camVideos.length > 0 && (
          <TextField
            select
            size="small"
            fullWidth
            label="Recorded Video (Simulated Playback)"
            value={selectedVideoId}
            onChange={(e) => setSelectedVideoId(Number(e.target.value))}
            sx={{ mb: 1.5 }}
          >
            {camVideos.map((v) => (
              <MenuItem key={v.id} value={v.id}>
                {v.filename} ({v.duration_sec.toFixed(1)}s)
              </MenuItem>
            ))}
          </TextField>
        )}

        {videoError && (
          <Alert severity="error" sx={{ mb: 1.5 }}>
            {videoError}
          </Alert>
        )}

        <Box
          sx={{
            position: "relative",
            width: "100%",
            aspectRatio: "16 / 9",
            bgcolor: "#020617",
            borderRadius: 1.5,
            overflow: "hidden",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          {selectedVideoId ? (
            <>
              <video
                key={selectedVideoId}
                ref={videoRef}
                src={authUrlWithToken(`/videos/${selectedVideoId}/stream`)}
                controls
                playsInline
                preload="metadata"
                loop
                muted
                onLoadedData={drawOverlay}
                onSeeked={drawOverlay}
                onTimeUpdate={drawOverlay}
                onPlay={() => setIsPlaying(true)}
                onPause={() => setIsPlaying(false)}
                onError={() =>
                  setVideoError(
                    "Video playback failed. Ensure the backend is running and the video stream is accessible."
                  )
                }
                style={{ width: "100%", height: "100%", objectFit: "contain" }}
              />
              <canvas
                ref={canvasRef}
                style={{
                  position: "absolute",
                  top: 0,
                  left: 0,
                  width: "100%",
                  height: "100%",
                  pointerEvents: "none",
                }}
              />
            </>
          ) : (
            <Typography variant="body2" color="text.secondary">
              No processed video available for this camera yet.
            </Typography>
          )}
        </Box>

        {selectedVideoId && (
          <Stack direction="row" spacing={1} sx={{ mt: 1.5, flexWrap: "wrap" }}>
            <Button
              size="small"
              variant="contained"
              startIcon={isPlaying ? <Pause /> : <PlayArrow />}
              onClick={handleTogglePlay}
            >
              {isPlaying ? "Pause" : "Play"}
            </Button>
            <Button size="small" variant="outlined" startIcon={<Replay />} onClick={handleRestart}>
              Restart
            </Button>
            <Button
              size="small"
              variant={showOverlays ? "contained" : "outlined"}
              color="secondary"
              startIcon={<Layers />}
              onClick={() => setShowOverlays((prev) => !prev)}
            >
              {showOverlays ? "Hide Overlays" : "Show Overlays"}
            </Button>
          </Stack>
        )}

        {currentFrameInfo && (
          <Box sx={{ mt: 1.5, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <Typography variant="caption" color="text.secondary">
              Score: <strong>{currentFrameInfo.smoothed_score.toFixed(3)}</strong> / Thresh:{" "}
              {currentFrameInfo.threshold_used.toFixed(3)} • Tracked People:{" "}
              {currentFrameInfo.person_count}
            </Typography>
            <Chip
              label={currentFrameInfo.is_anomaly ? "ANOMALY" : "NORMAL"}
              size="small"
              color={currentFrameInfo.is_anomaly ? "error" : "success"}
            />
          </Box>
        )}
      </CardContent>
    </Card>
  );
};

export const LiveMonitoringPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const preferredVideoId = searchParams.get("videoId")
    ? Number(searchParams.get("videoId"))
    : null;
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.get<Camera[]>("/cameras"), api.get<VideoItem[]>("/videos")])
      .then(([camRes, vidRes]) => {
        setCameras(camRes.data);
        setVideos(vidRes.data);
      })
      .catch((err) => {
        setLoadError(extractApiError(err, "Failed to load cameras and processed videos."));
      });
  }, []);

  return (
    <Box>
      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 2, flexWrap: "wrap", gap: 1 }}>
        <Typography variant="h4">Multi-Camera Monitoring</Typography>
        <Chip label="DEMO PLAYBACK — UPLOADED FOOTAGE (NOT LIVE CCTV)" color="warning" />
      </Box>

      <Alert severity="info" sx={{ mb: 3 }}>
        This view renders simulated live playback from processed MP4/AVI uploads with synchronized
        YOLOv8/OpenCV bounding boxes, ephemeral ByteTrack IDs, and anomaly overlays. RTSP camera URLs
        can be configured per camera for external stream ingestion.
      </Alert>

      {loadError && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {loadError}
        </Alert>
      )}

      <Grid container spacing={3}>
        {cameras.map((cam) => (
          <Grid item xs={12} md={6} key={cam.id}>
            <CameraMonitorTile
              camera={cam}
              videos={videos}
              preferredVideoId={preferredVideoId}
            />
          </Grid>
        ))}
      </Grid>
    </Box>
  );
};
