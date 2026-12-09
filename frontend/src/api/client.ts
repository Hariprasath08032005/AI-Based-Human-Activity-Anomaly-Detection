import axios from "axios";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1";

export const api = axios.create({
  baseURL: API_BASE,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("sentinel_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (resp) => resp,
  (err) => {
    if (err.response?.status === 401 && !window.location.pathname.startsWith("/login")) {
      localStorage.removeItem("sentinel_token");
      localStorage.removeItem("sentinel_user");
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

export interface Role {
  id: number;
  name: "admin" | "operator" | "analyst" | string;
  description?: string;
}

export interface User {
  id: number;
  email: string;
  username: string;
  full_name?: string;
  is_active: boolean;
  role: Role;
  created_at: string;
  last_login_at?: string;
}

export interface Camera {
  id: number;
  name: string;
  location_group: string;
  scene_description?: string;
  source_type: "upload" | "rtsp";
  rtsp_url_masked?: string;
  has_rtsp_url?: boolean;
  target_fps: number;
  resolution_width: number;
  resolution_height: number;
  roi_polygons?: number[][][];
  anomaly_threshold: number;
  adaptive_threshold_enabled: boolean;
  min_anomaly_duration_sec: number;
  retention_days: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProcessingJob {
  id: number;
  video_id: number;
  status: "pending" | "running" | "completed" | "failed";
  progress_pct: number;
  current_stage: string;
  frames_processed: number;
  total_frames: number;
  inference_mode: "trained" | "not_trained" | "demo_mode";
  avg_latency_ms?: number;
  error_message?: string;
  created_at: string;
}

export interface VideoItem {
  id: number;
  camera_id: number;
  filename: string;
  content_type: string;
  file_size_bytes: number;
  duration_sec: number;
  fps: number;
  width: number;
  height: number;
  frame_count: number;
  status: string;
  error_message?: string;
  metadata_json?: Record<string, any>;
  created_at: string;
  latest_job?: ProcessingJob;
}

export interface AnomalyDetection {
  id: number;
  video_id: number;
  frame_index: number;
  timestamp_sec: number;
  frame_score: number;
  smoothed_score: number;
  threshold_used: number;
  is_anomaly: boolean;
  person_count: number;
  detections_json?: Array<{
    track_id: number;
    bbox: number[];
    confidence: number;
    speed_px_per_sec: number;
    flow_magnitude_mean: number;
    object_anomaly_score: number;
  }>;
  heatmap_key?: string;
}

export interface IncidentFeedback {
  id: number;
  incident_id: number;
  user_id?: number;
  reviewer_username?: string;
  decision: "true_alert" | "false_alarm";
  notes?: string;
  suggested_threshold?: number;
  created_at: string;
}

export interface Incident {
  id: number;
  camera_id: number;
  camera_name?: string;
  video_id: number;
  start_timestamp_sec: number;
  end_timestamp_sec: number;
  peak_score: number;
  threshold_used: number;
  severity: "low" | "medium" | "high" | "critical";
  status: "unreviewed" | "true_alert" | "false_alarm";
  bounding_box?: { x1: number; y1: number; x2: number; y2: number; track_id?: number };
  explanation: string;
  clip_storage_key?: string;
  thumbnail_key?: string;
  reviewed_by?: number;
  reviewed_by_username?: string;
  reviewed_at?: string;
  created_at: string;
  feedback_items: IncidentFeedback[];
}

export interface NotificationItem {
  id: number;
  incident_id: number;
  severity: string;
  title: string;
  message: string;
  is_acknowledged: boolean;
  created_at: string;
}

export interface ModelVersion {
  id: number;
  name: string;
  camera_id?: number | null;
  camera_name?: string;
  architecture: string;
  version: string;
  checkpoint_key?: string;
  onnx_key?: string;
  status: string;
  is_active: boolean;
  training_dataset?: string;
  input_size: number;
  metrics?: Record<string, any>;
  notes?: string;
  created_at: string;
}

export interface AuditLog {
  id: number;
  user_id?: number;
  action: string;
  resource_type: string;
  resource_id?: string;
  details?: Record<string, any>;
  ip_address?: string;
  created_at: string;
}

export const authUrlWithToken = (path: string) => {
  const token = localStorage.getItem("sentinel_token") || "";
  return `${API_BASE}${path}?token=${encodeURIComponent(token)}`;
};

export function extractApiError(err: any, fallback: string): string {
  if (!err?.response) {
    return "Unable to connect to the backend server.";
  }
  const status = err.response.status;
  const detail = err.response.data?.detail;
  if ((status === 502 || status === 503 || status === 504) && !detail) {
    return "Unable to connect to the backend server.";
  }
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0];
    const field = Array.isArray(first?.loc) ? String(first.loc[first.loc.length - 1]) : "";
    if (field === "password" && String(first?.msg).includes("8")) {
      return "Password must contain at least 8 characters.";
    }
    if (field === "email") {
      return "Please enter a valid email address.";
    }
    return first?.msg || fallback;
  }
  return fallback;
}

export async function checkBackendHealth(): Promise<{ connected: boolean; detail: string }> {
  try {
    const res = await api.get("/health", { timeout: 3000 });
    if (res.data?.status === "healthy") {
      return { connected: true, detail: `Backend connected (DB: ${res.data.database})` };
    }
    return { connected: false, detail: "Backend degraded or database disconnected." };
  } catch {
    return { connected: false, detail: "Backend server unreachable at http://127.0.0.1:8000" };
  }
}
