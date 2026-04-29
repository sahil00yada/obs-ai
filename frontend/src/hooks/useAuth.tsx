import React, { createContext, useContext, useState } from 'react';
import type { UserData } from '../types';

interface AuthContextType {
  token: string | null;
  orgId: string | null;
  user: UserData | null;
  login: (email: string, password: string) => Promise<void>;
  register: (orgName: string, email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function parseUserFromToken(token: string): UserData {
  const payload = JSON.parse(atob(token.split('.')[1]));
  return {
    id: payload.sub ?? payload.user_id ?? '',
    email: payload.email ?? '',
    name: payload.name,
    role: payload.role ?? 'MEMBER',
    is_super_admin: payload.is_super_admin ?? false,
    org_id: payload.org_id ?? '',
  };
}

function storeSession(token: string, orgId: string, user: UserData) {
  localStorage.setItem('obs_token', token);
  localStorage.setItem('obs_orgId', orgId);
  localStorage.setItem('obs_user', JSON.stringify(user));
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(localStorage.getItem('obs_token'));
  const [orgId, setOrgId] = useState<string | null>(localStorage.getItem('obs_orgId'));
  const [user, setUser] = useState<UserData | null>(() => {
    const raw = localStorage.getItem('obs_user');
    return raw ? JSON.parse(raw) : null;
  });

  async function login(email: string, password: string) {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail ?? `HTTP ${res.status}`);
    }
    const data = await res.json();
    const newToken: string = data.access_token;
    const newOrgId: string = data.org_id;
    const newUser: UserData = {
      id: data.user_id,
      email,
      name: data.name,
      role: data.role,
      is_super_admin: false,
      org_id: newOrgId,
    };
    storeSession(newToken, newOrgId, newUser);
    setToken(newToken);
    setOrgId(newOrgId);
    setUser(newUser);
  }

  async function register(orgName: string, email: string, password: string) {
    const res = await fetch('/api/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ org_name: orgName, email, password }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail ?? `HTTP ${res.status}`);
    }
    const data = await res.json();
    const newToken: string = data.access_token;
    const newOrgId: string = data.org_id;
    const newUser: UserData = {
      id: data.user_id,
      email,
      name: data.name,
      role: data.role,
      is_super_admin: false,
      org_id: newOrgId,
    };
    storeSession(newToken, newOrgId, newUser);
    setToken(newToken);
    setOrgId(newOrgId);
    setUser(newUser);
  }

  function logout() {
    localStorage.removeItem('obs_token');
    localStorage.removeItem('obs_orgId');
    localStorage.removeItem('obs_user');
    setToken(null);
    setOrgId(null);
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ token, orgId, user, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within an AuthProvider');
  return context;
}
