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
import { api, AuditLog, User } from "../api/client";

export const AdminPage: React.FC = () => {
  const [users, setUsers] = useState<User[]>([]);
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [health, setHealth] = useState<any>(null);
  const [queue, setQueue] = useState<any>(null);
  const [privacy, setPrivacy] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const [uRes, lRes, hRes, qRes, pRes] = await Promise.all([
      api.get<User[]>("/users"),
      api.get<AuditLog[]>("/users/audit-logs", { params: { limit: 40 } }),
      api.get("/system/health"),
      api.get("/system/queue-status"),
      api.get("/system/privacy"),
    ]);
    setUsers(uRes.data);
    setLogs(lRes.data);
    setHealth(hRes.data);
    setQueue(qRes.data);
    setPrivacy(pRes.data);
  };

  useEffect(() => {
    load();
  }, []);

  const changeRole = async (userId: number, roleName: string) => {
    await api.patch(`/users/${userId}/role`, { role_name: roleName });
    setMsg(`Updated user #${userId} role to ${roleName}.`);
    await load();
  };

  const triggerRetention = async () => {
    const res = await api.post("/system/retention-cleanup");
    setMsg(`Retention cleanup completed: ${res.data.deleted_videos} expired videos deleted.`);
    await load();
  };

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        System Administration & Governance
      </Typography>
      {msg && <Alert severity="success" sx={{ mb: 2 }}>{msg}</Alert>}

      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid item xs={12} md={4}>
          <Card sx={{ height: "100%" }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>System Health</Typography>
              {health && (
                <>
                  <Chip label={health.status.toUpperCase()} color="success" size="small" sx={{ mb: 1 }} />
                  <Typography variant="body2">Database: {health.database}</Typography>
                  <Typography variant="body2">Storage: {health.storage_backend}</Typography>
                  <Typography variant="body2">Worker Mode: {health.celery_mode}</Typography>
                </>
              )}
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={4}>
          <Card sx={{ height: "100%" }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>Processing Queue</Typography>
              {queue && (
                <>
                  <Typography variant="body2">Pending: {queue.counts.pending}</Typography>
                  <Typography variant="body2">Running: {queue.counts.running}</Typography>
                  <Typography variant="body2">Completed: {queue.counts.completed}</Typography>
                  <Typography variant="body2">Failed: {queue.counts.failed}</Typography>
                </>
              )}
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} md={4}>
          <Card sx={{ height: "100%" }}>
            <CardContent>
              <Typography variant="h6" gutterBottom>Privacy & Retention</Typography>
              {privacy && (
                <>
                  <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1.5 }}>
                    {privacy.notice}
                  </Typography>
                  <Button size="small" variant="outlined" onClick={triggerRetention}>
                    Run Retention Cleanup
                  </Button>
                </>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      <Grid container spacing={3}>
        <Grid item xs={12} lg={6}>
          <Card>
            <CardContent>
              <Typography variant="h6" gutterBottom>User & Role Management</Typography>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Username</TableCell>
                    <TableCell>Email</TableCell>
                    <TableCell>Role</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {users.map((u) => (
                    <TableRow key={u.id}>
                      <TableCell>{u.username}</TableCell>
                      <TableCell>{u.email}</TableCell>
                      <TableCell>
                        <TextField
                          select
                          size="small"
                          value={u.role.name}
                          onChange={(e) => changeRole(u.id, e.target.value)}
                        >
                          <MenuItem value="admin">admin</MenuItem>
                          <MenuItem value="operator">operator</MenuItem>
                          <MenuItem value="analyst">analyst</MenuItem>
                        </TextField>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12} lg={6}>
          <Card>
            <CardContent>
              <Typography variant="h6" gutterBottom>Recent Audit Logs</Typography>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Action</TableCell>
                    <TableCell>Resource</TableCell>
                    <TableCell>User ID</TableCell>
                    <TableCell>Timestamp</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {logs.map((l) => (
                    <TableRow key={l.id}>
                      <TableCell>{l.action}</TableCell>
                      <TableCell>{l.resource_type} {l.resource_id || ""}</TableCell>
                      <TableCell>{l.user_id ?? "-"}</TableCell>
                      <TableCell>{new Date(l.created_at).toLocaleString()}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
};
