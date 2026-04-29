import { useRef, useState, useEffect } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { Check, ChevronDown, Layers, Plus, Radio, Sun, Moon, LogOut } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useVertical } from '../hooks/useVertical';
import { useAuth } from '../hooks/useAuth';
import { useTheme } from '../hooks/useTheme';
import NotificationBell from './NotificationBell';

function VerticalSwitcher() {
  const { verticals, activeVertical, setActiveVertical, hasVerticals } = useVertical();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handler(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  if (!hasVerticals) {
    return (
      <button
        type="button"
        onClick={() => navigate('/onboarding')}
        className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
      >
        <Plus size={12} />
        Create vertical
      </button>
    );
  }

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen(o => !o)}
        className="flex items-center gap-2 px-3 py-1.5 rounded-md text-sm font-medium bg-primary/10 text-primary hover:bg-primary/15 transition-colors"
      >
        <Layers size={13} className="shrink-0" />
        <span className="max-w-32 truncate">{activeVertical?.name ?? 'Select vertical'}</span>
        <ChevronDown size={12} className={cn('transition-transform', open && 'rotate-180')} />
      </button>

      {open && (
        <div className="absolute left-0 top-full mt-1.5 w-56 z-50 bg-card border border-border rounded-lg shadow-xl overflow-hidden">
          {verticals.map(v => (
            <button
              key={v.id}
              type="button"
              onClick={() => { setActiveVertical(v); setOpen(false); }}
              className={cn(
                'w-full flex items-center gap-2 px-3 py-2.5 text-sm text-left transition-colors',
                v.id === activeVertical?.id
                  ? 'bg-primary/10 text-primary font-medium'
                  : 'text-foreground hover:bg-muted',
              )}
            >
              <Check size={12} className={cn(v.id !== activeVertical?.id && 'invisible')} />
              <div className="flex-1 min-w-0">
                <div className="truncate">{v.name}</div>
                {v.service_count != null && (
                  <div className="text-[10px] text-muted-foreground">{v.service_count} services</div>
                )}
              </div>
            </button>
          ))}
          <div className="border-t border-border">
            <button
              type="button"
              onClick={() => { navigate('/onboarding'); setOpen(false); }}
              className="w-full flex items-center gap-2 px-3 py-2 text-xs text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
            >
              <Plus size={11} />
              Add vertical
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function TopNav() {
  const { logout, user } = useAuth();
  const { theme, toggle } = useTheme();
  const [userOpen, setUserOpen] = useState(false);
  const userRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handler(e: MouseEvent) {
      if (userRef.current && !userRef.current.contains(e.target as Node)) setUserOpen(false);
    }
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  return (
    <header className="sticky top-0 z-40 flex items-center gap-4 px-6 h-14 border-b border-border bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/60">
      {/* Logo */}
      <div className="flex items-center gap-2 shrink-0 mr-4">
        <div className="w-6 h-6 rounded-md bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center">
          <Radio size={12} className="text-white" />
        </div>
        <span className="font-semibold text-sm">ObsAI</span>
      </div>

      {/* Vertical switcher */}
      <VerticalSwitcher />

      <div className="flex-1" />

      {/* Right side */}
      <div className="flex items-center gap-2">
        <NotificationBell />

        {/* Theme toggle */}
        <button
          type="button"
          onClick={toggle}
          className="flex items-center justify-center w-8 h-8 rounded-md text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
          aria-label="Toggle theme"
        >
          {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
        </button>

        {/* User menu */}
        <div ref={userRef} className="relative">
          <button
            type="button"
            onClick={() => setUserOpen(o => !o)}
            className="flex items-center gap-2 px-2.5 py-1.5 rounded-md text-sm hover:bg-accent transition-colors"
          >
            <div className="w-6 h-6 rounded-full bg-primary/20 flex items-center justify-center text-xs font-semibold text-primary">
              {user?.name?.charAt(0)?.toUpperCase() ?? '?'}
            </div>
            <span className="max-w-24 truncate text-xs font-medium hidden sm:block">{user?.name}</span>
          </button>

          {userOpen && (
            <div className="absolute right-0 top-full mt-1.5 w-48 z-50 bg-card border border-border rounded-lg shadow-xl overflow-hidden">
              <div className="px-3 py-2.5 border-b border-border">
                <div className="text-xs font-medium truncate">{user?.name}</div>
                <div className="text-[10px] text-muted-foreground truncate">{user?.email}</div>
                <div className="text-[10px] text-primary/80 font-medium mt-0.5">
                  {user?.is_super_admin ? 'Super Admin' : user?.role}
                </div>
              </div>
              <NavLink
                to="/settings"
                onClick={() => setUserOpen(false)}
                className="flex items-center gap-2 px-3 py-2 text-sm text-foreground hover:bg-muted transition-colors"
              >
                Settings
              </NavLink>
              <button
                type="button"
                onClick={logout}
                className="w-full flex items-center gap-2 px-3 py-2 text-sm text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors"
              >
                <LogOut size={13} />
                Sign out
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
