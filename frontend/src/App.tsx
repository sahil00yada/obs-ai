import { useEffect } from 'react';
import { Routes, Route, Navigate, NavLink, useLocation } from 'react-router-dom';
import { toast } from '@/lib/toast';
import { useUIStore } from '@/store/ui';
import TopNav from './components/TopNav';
import DashboardPage from './pages/Dashboard';
import IncidentsPage from './pages/Incidents';
import IncidentDetailPage from './pages/IncidentDetail';
import ServicesPage from './pages/Services';
import OnboardingPage from './pages/Onboarding';
import SettingsPage from './pages/Settings';
import BaselineExplorerPage from './pages/BaselineExplorer';
import CommitReviewsPage from './pages/CommitReviews';
import CommitReviewDetailPage from './pages/CommitReviewDetail';
import TeamPage from './pages/Team';
import MaintenancePage from './pages/Maintenance';
import SuperAdminPage from './pages/SuperAdmin';
import AcceptInvitePage from './pages/AcceptInvite';
import SetupGuidePage from './pages/SetupGuide';
import LoginPage from './pages/Login';
import RegisterPage from './pages/Register';
import ForgotPasswordPage from './pages/ForgotPassword';
import ResetPasswordPage from './pages/ResetPassword';
import { useAuth } from './hooks/useAuth';
import { useVertical } from './hooks/useVertical';
import { Skeleton } from '@/components/ui/skeleton';
import { cn } from '@/lib/utils';
import {
  Activity, AlertTriangle, Server, BarChart2, GitCommit, Settings, Users, ShieldAlert, BookOpen, Wrench,
} from 'lucide-react';

const baseNavLinks = [
  { name: 'Dashboard',    path: '/',             icon: Activity },
  { name: 'Incidents',    path: '/incidents',    icon: AlertTriangle },
  { name: 'Services',     path: '/services',     icon: Server },
  { name: 'Code Reviews', path: '/code-reviews', icon: GitCommit },
  { name: 'Baselines',    path: '/baselines',    icon: BarChart2 },
  { name: 'Team',         path: '/team',         icon: Users },
  { name: 'Maintenance',  path: '/maintenance',  icon: Wrench },
  { name: 'Setup Guide',  path: '/setup',        icon: BookOpen },
  { name: 'Settings',     path: '/settings',     icon: Settings },
];

const superAdminLink = { name: 'Super Admin', path: '/superadmin', icon: ShieldAlert };

function AppShell() {
  const { hasVerticals, isLoading } = useVertical();
  const { user } = useAuth();
  const location = useLocation();
  const navLinks = user?.is_super_admin ? [...baseNavLinks, superAdminLink] : baseNavLinks;
  const isOnboarding = location.pathname === '/onboarding';
  const { hasToastedNav, markNavToasted } = useUIStore();

  useEffect(() => {
    if (!isLoading && !hasVerticals && !isOnboarding && !hasToastedNav(location.key)) {
      markNavToasted(location.key);
      toast.warning('Setup required', {
        description: 'Create a vertical to start monitoring. Services will auto-register from your OTel data.',
      });
    }
  }, [isLoading, hasVerticals, isOnboarding, location.key]);

  if (isLoading) {
    return (
      <div className="flex flex-col min-h-screen bg-background">
        <div className="h-14 border-b bg-background/95" />
        <main className="flex-1 p-8 space-y-6">
          <Skeleton className="h-8 w-48" />
          <div className="grid grid-cols-4 gap-4">
            {[...Array(4)].map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
          </div>
          <Skeleton className="h-48 rounded-xl" />
        </main>
      </div>
    );
  }

  if (!hasVerticals && !isOnboarding) {
    return <Navigate to="/onboarding" replace />;
  }

  return (
    <div className="flex flex-col min-h-screen bg-background">
      <TopNav />

      {/* Secondary nav bar */}
      <div className="border-b border-border bg-background">
        <div className="max-w-7xl mx-auto px-6">
          <nav className="flex items-center gap-1 h-10 overflow-x-auto scrollbar-none">
            {navLinks.map(({ name, path, icon: Icon }) => (
              <NavLink key={name} to={path} end={path === '/'}>
                {({ isActive }) => (
                  <div className={cn(
                    'flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-colors',
                    isActive
                      ? 'bg-primary/10 text-primary'
                      : 'text-muted-foreground hover:text-foreground hover:bg-accent',
                  )}>
                    <Icon size={13} />
                    {name}
                  </div>
                )}
              </NavLink>
            ))}
          </nav>
        </div>
      </div>

      <main className="flex-1 overflow-y-auto scrollbar-thin">
        <div className="max-w-7xl mx-auto px-6 py-6">
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/incidents" element={<IncidentsPage />} />
            <Route path="/incidents/:id" element={<IncidentDetailPage />} />
            <Route path="/services" element={<ServicesPage />} />
            <Route path="/onboarding" element={<OnboardingPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/baselines" element={<BaselineExplorerPage />} />
            <Route path="/code-reviews" element={<CommitReviewsPage />} />
            <Route path="/code-reviews/:id" element={<CommitReviewDetailPage />} />
            <Route path="/team" element={<TeamPage />} />
            <Route path="/maintenance" element={<MaintenancePage />} />
            <Route path="/setup" element={<SetupGuidePage />} />
            <Route path="/superadmin" element={<SuperAdminPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}

export default function App() {
  const { token } = useAuth();

  if (!token) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/accept-invite" element={<AcceptInvitePage />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }

  return <AppShell />;
}
