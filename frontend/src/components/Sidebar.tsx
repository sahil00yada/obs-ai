import React, { useState, useRef, useEffect } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { useTheme } from '../hooks/useTheme';
import { useVertical } from '../hooks/useVertical';
import {
  Activity, AlertTriangle, Server, BarChart2,
  Plus, Settings, Sun, Moon, LogOut, Radio,
  ChevronDown, Check, Layers, Zap, GitCommit,
} from 'lucide-react';
import { cn } from '@/lib/utils';

const navLinks = [
  { name: 'Dashboard',         path: '/',             icon: Activity },
  { name: 'Incidents',         path: '/incidents',    icon: AlertTriangle },
  { name: 'Services',          path: '/services',     icon: Server },
  { name: 'Code Reviews',      path: '/code-reviews', icon: GitCommit },
  { name: 'Baseline Explorer', path: '/baselines',    icon: BarChart2 },
  { name: 'Settings',          path: '/settings',     icon: Settings },
];

function VerticalSwitcher() {
  const { verticals, activeVertical, setActiveVertical, hasVerticals } = useVertical();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  // Close dropdown when clicking outside
  useEffect(() => {
    function handler(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  if (!hasVerticals) return null;

  return (
    <div ref={ref} className="relative px-2 pb-1">
      <button
        type="button"
        onClick={() => setOpen(o => !o)}
        aria-label="Switch vertical"
        className={cn(
          'w-full flex items-center gap-2 px-3 py-2 rounded-md text-sm font-medium transition-colors',
          'bg-primary/10 text-primary hover:bg-primary/15',
        )}
      >
        <Layers size={14} className="shrink-0" />
        <span className="flex-1 truncate text-left">{activeVertical?.name ?? 'Select vertical'}</span>
        <ChevronDown size={13} className={cn('shrink-0 transition-transform', open && 'rotate-180')} />
      </button>

      {open && verticals.length > 1 && (
        <div className="absolute left-2 right-2 top-full mt-1 z-50 bg-card border border-border rounded-lg shadow-lg overflow-hidden">
          {verticals.map(v => (
            <button
              key={v.id}
              type="button"
              onClick={() => { setActiveVertical(v); setOpen(false); }}
              className={cn(
                'w-full flex items-center gap-2 px-3 py-2.5 text-sm text-left transition-colors',
                v.id === activeVertical?.id
                  ? 'bg-primary/10 text-primary font-medium'
                  : 'text-foreground hover:bg-muted'
              )}
            >
              <Check size={13} className={cn('shrink-0', v.id !== activeVertical?.id && 'invisible')} />
              <div className="flex-1 min-w-0">
                <div className="truncate font-medium">{v.name}</div>
                {v.service_count != null && (
                  <div className="text-[10px] text-muted-foreground">{v.service_count} services</div>
                )}
              </div>
            </button>
          ))}
          <div className="border-t border-border">
            <NavLink to="/onboarding" onClick={() => setOpen(false)}>
              <div className="flex items-center gap-2 px-3 py-2.5 text-xs text-muted-foreground hover:text-foreground hover:bg-muted transition-colors">
                <Zap size={11} />
                Add vertical
              </div>
            </NavLink>
          </div>
        </div>
      )}
    </div>
  );
}

export default function Sidebar() {
  const { logout, user } = useAuth();
  const { theme, toggle } = useTheme();
  const navigate = useNavigate();

  return (
    <aside className={cn(
      'w-60 shrink-0 flex flex-col min-h-screen border-r',
      'bg-[hsl(var(--sidebar))] border-[hsl(var(--sidebar-border))]',
    )}>
      {/* Logo */}
      <div className="flex items-center gap-2.5 px-4 py-5 border-b border-[hsl(var(--sidebar-border))]">
        <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-blue-500 to-indigo-600 shrink-0 flex items-center justify-center">
          <Radio size={13} className="text-white" />
        </div>
        <div>
          <span className="font-semibold text-sm text-foreground leading-none">ObsAI</span>
          <p className="text-[10px] text-muted-foreground mt-0.5 leading-none">Observability Platform</p>
        </div>
      </div>

      {/* Vertical switcher */}
      <div className="px-0 pt-3 pb-1">
        <p className="text-[10px] font-medium text-muted-foreground uppercase tracking-wider px-5 mb-1.5">Vertical</p>
        <VerticalSwitcher />
      </div>

      {/* Nav */}
      <nav className="flex-1 px-2 py-2 flex flex-col gap-0.5">
        <p className="text-[10px] font-medium text-muted-foreground uppercase tracking-wider px-3 mb-1 mt-1">Navigation</p>
        {navLinks.map(({ name, path, icon: Icon }) => (
          <NavLink key={name} to={path} end={path === '/'}>
            {({ isActive }) => (
              <div className={cn(
                'flex items-center gap-2.5 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer',
                isActive
                  ? 'bg-primary/10 text-primary'
                  : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
              )}>
                <Icon size={15} className="shrink-0" />
                {name}
              </div>
            )}
          </NavLink>
        ))}
      </nav>

      {/* Add service CTA */}
      <div className="px-2 pb-3">
        <button
          type="button"
          onClick={() => navigate('/onboarding')}
          className="w-full flex items-center gap-2 px-3 py-2 rounded-md text-sm font-medium bg-primary text-primary-foreground hover:bg-primary/90 transition-colors"
        >
          <Plus size={14} className="shrink-0" />
          Add Service
        </button>
      </div>

      {/* Bottom: theme + user */}
      <div className="px-2 py-3 border-t border-[hsl(var(--sidebar-border))] space-y-1">
        <button
          type="button"
          onClick={toggle}
          className="w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-sm text-muted-foreground hover:bg-accent hover:text-accent-foreground transition-colors"
        >
          {theme === 'dark' ? <Sun size={15} className="shrink-0" /> : <Moon size={15} className="shrink-0" />}
          {theme === 'dark' ? 'Light mode' : 'Dark mode'}
        </button>

        <div className="px-3 py-2 space-y-0.5">
          <div className="text-xs font-medium text-foreground truncate">{user?.name ?? user?.email}</div>
          <div className="text-[10px] text-muted-foreground truncate">{user?.email}</div>
          <div className="text-[10px] font-medium text-primary/80 mt-0.5">
            {user?.is_super_admin ? 'Super Admin' : user?.role}
          </div>
        </div>

        <button
          type="button"
          onClick={logout}
          className="w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-sm text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors"
        >
          <LogOut size={15} className="shrink-0" />
          Sign out
        </button>
      </div>
    </aside>
  );
}
