import React, { createContext, useContext, useEffect, useState } from "react";
import { api, User } from "../api/client";

interface AuthContextValue {
  user: User | null;
  token: string | null;
  loading: boolean;
  login: (usernameOrEmail: string, password: string) => Promise<void>;
  register: (payload: {
    email: string;
    username: string;
    full_name?: string;
    password: string;
  }) => Promise<void>;
  logout: () => Promise<void>;
  hasRole: (...roles: string[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(() => {
    const raw = localStorage.getItem("sentinel_user");
    return raw ? JSON.parse(raw) : null;
  });
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem("sentinel_token")
  );
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    const verify = async () => {
      if (!token) {
        setLoading(false);
        return;
      }
      try {
        const res = await api.get<User>("/auth/me");
        setUser(res.data);
        localStorage.setItem("sentinel_user", JSON.stringify(res.data));
      } catch {
        localStorage.removeItem("sentinel_token");
        localStorage.removeItem("sentinel_user");
        setToken(null);
        setUser(null);
      } finally {
        setLoading(false);
      }
    };
    verify();
  }, [token]);

  const login = async (usernameOrEmail: string, password: string) => {
    const res = await api.post("/auth/login", {
      username_or_email: usernameOrEmail,
      password,
    });
    const { access_token, user: loggedUser } = res.data;
    localStorage.setItem("sentinel_token", access_token);
    localStorage.setItem("sentinel_user", JSON.stringify(loggedUser));
    setToken(access_token);
    setUser(loggedUser);
  };

  const register = async (payload: {
    email: string;
    username: string;
    full_name?: string;
    password: string;
  }) => {
    await api.post("/auth/register", payload);
  };

  const logout = async () => {
    try {
      if (token) {
        await api.post("/auth/logout");
      }
    } catch {
      // ignore logout error
    } finally {
      localStorage.removeItem("sentinel_token");
      localStorage.removeItem("sentinel_user");
      setToken(null);
      setUser(null);
    }
  };

  const hasRole = (...roles: string[]) => {
    return !!user && roles.includes(user.role.name);
  };

  return (
    <AuthContext.Provider
      value={{ user, token, loading, login, register, logout, hasRole }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
};
