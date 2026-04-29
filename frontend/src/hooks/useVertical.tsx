/**
 * Global vertical context.
 *
 * - Fetches all org verticals on mount.
 * - Persists the selected vertical ID in localStorage.
 * - Auto-selects the first vertical if none is stored.
 * - Exposes { verticals, activeVertical, setActiveVertical, isLoading, hasVerticals }
 *
 * All pages consume useVertical() to scope their API calls.
 */
import React, { createContext, useContext, useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import type { Vertical } from '../types';
import { useAuth } from './useAuth';

const STORAGE_KEY = 'obs_vertical_id';

interface VerticalContextValue {
  verticals: Vertical[];
  activeVertical: Vertical | null;
  setActiveVertical: (v: Vertical) => void;
  isLoading: boolean;
  hasVerticals: boolean;
}

const VerticalContext = createContext<VerticalContextValue>({
  verticals: [],
  activeVertical: null,
  setActiveVertical: () => {},
  isLoading: true,
  hasVerticals: false,
});

async function fetchVerticals(): Promise<Vertical[]> {
  const token = localStorage.getItem('obs_token');
  if (!token) return [];
  const res = await fetch('/v1/verticals', {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (res.status === 401) {
    // Token expired — clear session and redirect to login
    localStorage.removeItem('obs_token');
    window.location.href = '/login';
    return [];
  }
  if (!res.ok) return [];
  const data = await res.json();
  return data.verticals ?? [];
}

export function VerticalProvider({ children }: { children: React.ReactNode }) {
  const [activeId, setActiveId] = useState<string | null>(
    () => localStorage.getItem(STORAGE_KEY)
  );
  const { token } = useAuth();

  const { data: verticals = [], isLoading } = useQuery<Vertical[]>({
    queryKey: ['verticals', token],
    queryFn: fetchVerticals,
    staleTime: 60_000,
    refetchOnWindowFocus: false,
    enabled: !!token,
  });

  // Auto-select first vertical if stored ID is gone or nothing stored
  useEffect(() => {
    if (isLoading || verticals.length === 0) return;
    const stored = verticals.find(v => v.id === activeId);
    if (!stored) {
      const first = verticals[0];
      setActiveId(first.id);
      localStorage.setItem(STORAGE_KEY, first.id);
    }
  }, [verticals, isLoading, activeId]);

  const activeVertical = verticals.find(v => v.id === activeId) ?? null;

  function setActiveVertical(v: Vertical) {
    setActiveId(v.id);
    localStorage.setItem(STORAGE_KEY, v.id);
  }

  return (
    <VerticalContext.Provider value={{
      verticals,
      activeVertical,
      setActiveVertical,
      isLoading,
      hasVerticals: verticals.length > 0,
    }}>
      {children}
    </VerticalContext.Provider>
  );
}

export function useVertical() {
  return useContext(VerticalContext);
}

/** Returns the IANA timezone of the active vertical, defaulting to UTC. */
export function useTz(): string {
  const { activeVertical } = useContext(VerticalContext);
  return activeVertical?.timezone || 'UTC';
}
