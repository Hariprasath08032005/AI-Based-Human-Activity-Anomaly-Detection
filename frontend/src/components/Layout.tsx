import React, { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  AppBar,
  Badge,
  Box,
  Chip,
  Divider,
  Drawer,
  IconButton,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Popover,
  Toolbar,
  Tooltip,
  Typography,
  Button,
} from "@mui/material";
import {
  AdminPanelSettings,
  Analytics,
  CloudUpload,
  Dashboard,
  Logout,
  Memory,
  Menu as MenuIcon,
  Notifications,
  ReportProblem,
  Security,
  Videocam,
  Visibility,
} from "@mui/icons-material";
import { useAuth } from "../context/AuthContext";
import { useAlerts } from "../context/WebSocketContext";

const DRAWER_WIDTH = 248;

export const Layout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, logout, hasRole } = useAuth();
  const { alerts, unacknowledgedCount, acknowledgeAlert } = useAlerts();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [alertAnchor, setAlertAnchor] = useState<HTMLElement | null>(null);

  const navItems = [
    { label: "Dashboard", path: "/dashboard", icon: <Dashboard /> },
    { label: "Live Monitoring", path: "/live", icon: <Visibility /> },
    { label: "Video Upload", path: "/upload", icon: <CloudUpload /> },
    { label: "Incidents", path: "/incidents", icon: <ReportProblem /> },
    { label: "Analytics", path: "/analytics", icon: <Analytics /> },
    { label: "Cameras", path: "/cameras", icon: <Videocam /> },
    { label: "Models", path: "/models", icon: <Memory /> },
    { label: "Admin", path: "/admin", icon: <AdminPanelSettings />, roles: ["admin"] },
  ].filter((item) => !item.roles || (user && item.roles.includes(user.role.name)));

  const drawerContent = (
    <Box sx={{ height: "100%", display: "flex", flexDirection: "column" }}>
      <Box sx={{ p: 2.5, display: "flex", alignItems: "center", gap: 1.5 }}>
        <Security color="primary" fontSize="large" />
        <Box>
          <Typography variant="subtitle1" fontWeight={700} lineHeight={1.1}>
            SentinelAI
          </Typography>
          <Typography variant="caption" color="text.secondary">
            Activity Anomaly SOC
          </Typography>
        </Box>
      </Box>
      <Divider />
      <List sx={{ flex: 1, px: 1.5, py: 2 }}>
        {navItems.map((item) => {
          const active = location.pathname === item.path;
          return (
            <ListItemButton
              key={item.path}
              selected={active}
              onClick={() => {
                navigate(item.path);
                setMobileOpen(false);
              }}
              sx={{
                borderRadius: 2,
                mb: 0.5,
                "&.Mui-selected": {
                  bgcolor: "rgba(56, 189, 248, 0.14)",
                  color: "primary.light",
                  "& .MuiListItemIcon-root": { color: "primary.light" },
                },
              }}
            >
              <ListItemIcon sx={{ minWidth: 38 }}>{item.icon}</ListItemIcon>
              <ListItemText primary={item.label} primaryTypographyProps={{ fontSize: 14, fontWeight: 500 }} />
            </ListItemButton>
          );
        })}
      </List>
      <Divider />
      <Box sx={{ p: 2 }}>
        <Typography variant="caption" color="text.secondary" display="block">
          Signed in as
        </Typography>
        <Typography variant="body2" fontWeight={600} noWrap>
          {user?.username}
        </Typography>
        <Chip
          label={user?.role.name.toUpperCase()}
          size="small"
          color={user?.role.name === "admin" ? "secondary" : "primary"}
          variant="outlined"
          sx={{ mt: 0.75 }}
        />
      </Box>
    </Box>
  );

  return (
    <Box sx={{ display: "flex", minHeight: "100vh", bgcolor: "background.default" }}>
      <AppBar
        position="fixed"
        elevation={0}
        sx={{
          width: { md: `calc(100% - ${DRAWER_WIDTH}px)` },
          ml: { md: `${DRAWER_WIDTH}px` },
          bgcolor: "rgba(11, 17, 32, 0.88)",
          backdropFilter: "blur(8px)",
          borderBottom: "1px solid rgba(148, 163, 184, 0.14)",
        }}
      >
        <Toolbar>
          <IconButton
            color="inherit"
            edge="start"
            onClick={() => setMobileOpen(!mobileOpen)}
            sx={{ mr: 2, display: { md: "none" } }}
          >
            <MenuIcon />
          </IconButton>
          <Typography variant="h6" sx={{ flexGrow: 1, fontSize: 16 }}>
            {navItems.find((n) => n.path === location.pathname)?.label || "SentinelAI"}
          </Typography>

          <Tooltip title="Privacy-First: No Face Recognition / Persistent ID">
            <Chip
              label="No Face ID"
              size="small"
              color="success"
              variant="outlined"
              sx={{ mr: 2, display: { xs: "none", sm: "inline-flex" } }}
            />
          </Tooltip>

          <IconButton color="inherit" onClick={(e) => setAlertAnchor(e.currentTarget)} sx={{ mr: 1 }}>
            <Badge badgeContent={unacknowledgedCount} color="error">
              <Notifications />
            </Badge>
          </IconButton>

          <Popover
            open={Boolean(alertAnchor)}
            anchorEl={alertAnchor}
            onClose={() => setAlertAnchor(null)}
            anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
            transformOrigin={{ vertical: "top", horizontal: "right" }}
          >
            <Box sx={{ width: 340, maxHeight: 420, overflowY: "auto", p: 2 }}>
              <Typography variant="subtitle2" fontWeight={700} gutterBottom>
                Recent Incident Alerts ({unacknowledgedCount} unread)
              </Typography>
              <Divider sx={{ mb: 1 }} />
              {alerts.length === 0 ? (
                <Typography variant="body2" color="text.secondary">
                  No alerts recorded yet.
                </Typography>
              ) : (
                alerts.slice(0, 10).map((a) => (
                  <Box
                    key={a.id}
                    sx={{
                      p: 1.25,
                      mb: 1,
                      borderRadius: 1.5,
                      bgcolor: a.is_acknowledged ? "transparent" : "rgba(239, 68, 68, 0.08)",
                      border: "1px solid rgba(148, 163, 184, 0.14)",
                    }}
                  >
                    <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <Typography variant="caption" fontWeight={700} color="error.light">
                        {a.severity.toUpperCase()}
                      </Typography>
                      <Box sx={{ display: "flex", gap: 0.5 }}>
                        <Button
                          size="small"
                          onClick={() => {
                            setAlertAnchor(null);
                            navigate(`/incidents?incidentId=${a.incident_id}`);
                          }}
                        >
                          View
                        </Button>
                        {!a.is_acknowledged && hasRole("admin", "operator") && (
                          <Button size="small" onClick={() => acknowledgeAlert(a.id)}>
                            Ack
                          </Button>
                        )}
                      </Box>
                    </Box>
                    <Typography variant="body2" fontWeight={600}>
                      {a.title}
                    </Typography>
                    <Typography variant="caption" color="text.secondary" display="block">
                      {a.message}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      {new Date(a.created_at).toLocaleString()}
                    </Typography>
                  </Box>
                ))
              )}
            </Box>
          </Popover>

          <Tooltip title="Sign Out">
            <IconButton color="inherit" onClick={logout}>
              <Logout />
            </IconButton>
          </Tooltip>
        </Toolbar>
      </AppBar>

      <Box component="nav" sx={{ width: { md: DRAWER_WIDTH }, flexShrink: { md: 0 } }}>
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={() => setMobileOpen(false)}
          ModalProps={{ keepMounted: true }}
          sx={{
            display: { xs: "block", md: "none" },
            "& .MuiDrawer-paper": { width: DRAWER_WIDTH, bgcolor: "background.paper" },
          }}
        >
          {drawerContent}
        </Drawer>
        <Drawer
          variant="permanent"
          sx={{
            display: { xs: "none", md: "block" },
            "& .MuiDrawer-paper": { width: DRAWER_WIDTH, bgcolor: "background.paper" },
          }}
          open
        >
          {drawerContent}
        </Drawer>
      </Box>

      <Box
        component="main"
        sx={{
          flexGrow: 1,
          p: { xs: 2, md: 3 },
          mt: 8,
          width: { md: `calc(100% - ${DRAWER_WIDTH}px)` },
        }}
      >
        {children}
      </Box>
    </Box>
  );
};
