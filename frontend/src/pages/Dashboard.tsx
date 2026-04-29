import React from 'react';
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import { useDashboard } from '../hooks/useApi';
import { useVertical } from '../hooks/useVertical';
import { Card, CardContent, CardHeader, CardTitle, CardValue } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { PageHeader } from '@/components/PageHeader';
import { Link } from 'react-router-dom';
import { formatDistanceToNow } from 'date-fns';
import { cn } from '@/lib/utils';
import type { Incident } from '../types';

function StatusDot({ status }: { status: string }) {
  return (
    <span className={cn(
      'inline-block w-2 h-2 rounded-full shrink-0',
      status === 'healthy' ? 'bg-emerald-500' : status === 'degraded' ? 'bg-amber-500' : 'bg-red-500'
    )} />
  );
}

function SeverityBadge({ severity }: { severity: string }) {
  const v = severity?.toUpperCase();
  if (v === 'P1') return <Badge variant="destructive">P1</Badge>;
  if (v === 'P2') return <Badge variant="destructive" className="bg-orange-500/10 text-orange-500 border-orange-500/20">P2</Badge>;
  if (v === 'P3') return <Badge variant="warning">P3</Badge>;
  return <Badge variant="secondary">{severity}</Badge>;
}

function KpiSkeleton() {
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
      {[...Array(4)].map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
    </div>
  );
}

export default function DashboardPage() {
  const { activeVertical } = useVertical();
  const { data, isLoading } = useDashboard(activeVertical?.id);

  const kpis = data?.kpis;
  const chart = data?.hourly_chart ?? [];
  const serviceHealth = data?.service_health ?? [];
  const recentIncidents = data?.recent_incidents ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Real-time service health and incident overview"
        actions={
          <div className="flex items-center gap-1.5 text-xs text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-3 py-1.5 rounded-full">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            Live
          </div>
        }
      />

      {/* KPI row */}
      {isLoading && !data ? <KpiSkeleton /> : (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <Card>
            <CardHeader><CardTitle>Active Services</CardTitle></CardHeader>
            <CardContent>
              <CardValue>{kpis?.active_services ?? '—'}</CardValue>
              <p className="text-xs text-muted-foreground mt-1">sending telemetry</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Open Incidents</CardTitle></CardHeader>
            <CardContent>
              <CardValue className={(kpis?.open_incidents ?? 0) > 0 ? 'text-destructive' : 'text-emerald-500'}>
                {kpis?.open_incidents ?? '—'}
              </CardValue>
              <p className="text-xs text-muted-foreground mt-1">require attention</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Avg MTTR</CardTitle></CardHeader>
            <CardContent>
              <CardValue>
                {kpis?.avg_mttr_minutes != null ? `${Math.round(kpis.avg_mttr_minutes)}m` : '—'}
              </CardValue>
              <p className="text-xs text-muted-foreground mt-1">mean time to resolve</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Root Cause Accuracy</CardTitle></CardHeader>
            <CardContent>
              <CardValue className={(kpis?.root_cause_accuracy ?? 0) > 70 ? 'text-emerald-500' : 'text-amber-500'}>
                {kpis?.root_cause_accuracy != null ? `${kpis.root_cause_accuracy}%` : '—'}
              </CardValue>
              <p className="text-xs text-muted-foreground mt-1">LLM confirmed accuracy</p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Error rate chart */}
      {isLoading && !data ? (
        <Skeleton className="h-48 rounded-xl" />
      ) : chart.length > 1 && (
        <Card>
          <CardHeader>
            <CardTitle>Error rate — last 24 hours</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-44">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chart} margin={{ top: 2, right: 4, left: -16, bottom: 0 }}>
                  <defs>
                    <linearGradient id="errGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%"  stopColor="hsl(var(--destructive))" stopOpacity={0.25} />
                      <stop offset="95%" stopColor="hsl(var(--destructive))" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
                  <XAxis dataKey="hour" tick={{ fontSize: 10, fill: 'hsl(var(--muted-foreground))' }} tickLine={false} axisLine={false} />
                  <YAxis tick={{ fontSize: 10, fill: 'hsl(var(--muted-foreground))' }} tickLine={false} axisLine={false} tickFormatter={v => `${v}%`} />
                  <Tooltip
                    contentStyle={{ background: 'hsl(var(--card))', border: '1px solid hsl(var(--border))', borderRadius: 8, fontSize: 12 }}
                    formatter={(v: number) => [`${v}%`, 'Error rate']}
                  />
                  <Area type="monotone" dataKey="error_rate" stroke="hsl(var(--destructive))" fill="url(#errGrad)" strokeWidth={1.5} dot={false} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Two-column: service health + recent incidents */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Service health */}
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle>Service health</CardTitle>
              <Link to="/services" className="text-xs text-primary hover:underline">Manage →</Link>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {isLoading && !data ? (
              <div className="p-4 space-y-2">
                {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-10 rounded-lg" />)}
              </div>
            ) : serviceHealth.length === 0 ? (
              <div className="py-12 text-center text-sm text-muted-foreground">
                <p>No services sending telemetry yet.</p>
                <Link to="/services" className="text-primary text-xs hover:underline mt-1 inline-block">Go to Services →</Link>
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Service</TableHead>
                    <TableHead>Env</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Incidents</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {serviceHealth.map(s => (
                    <TableRow key={s.service_id}>
                      <TableCell className="font-medium text-sm">{s.service_name}</TableCell>
                      <TableCell>
                        <Badge variant="outline" className="text-xs">{s.environment}</Badge>
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <StatusDot status={s.status} />
                          <span className="text-xs capitalize text-muted-foreground">{s.status}</span>
                        </div>
                      </TableCell>
                      <TableCell className="text-right text-sm">
                        {s.open_incidents > 0
                          ? <span className="text-destructive font-semibold">{s.open_incidents}</span>
                          : <span className="text-muted-foreground">0</span>
                        }
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        {/* Recent incidents */}
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle>Recent incidents</CardTitle>
              <Link to="/incidents" className="text-xs text-primary hover:underline">View all →</Link>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {isLoading && !data ? (
              <div className="space-y-2">
                {[...Array(4)].map((_, i) => <Skeleton key={i} className="h-14 rounded-lg" />)}
              </div>
            ) : recentIncidents.length === 0 ? (
              <div className="py-8 text-center text-sm text-muted-foreground">
                No incidents yet — all systems nominal.
              </div>
            ) : (
              recentIncidents.slice(0, 6).map(inc => (
                <Link key={inc.id} to={`/incidents/${inc.id}`} className="block group">
                  <div className="flex items-start gap-3 px-3 py-2.5 rounded-lg border border-border/60 group-hover:border-border group-hover:bg-muted/40 transition-all">
                    <SeverityBadge severity={inc.severity} />
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-medium text-foreground truncate leading-tight">
                        {inc.service_name ?? inc.service_id}
                      </div>
                      <div className="text-xs text-muted-foreground mt-0.5 line-clamp-1">
                        {inc.llm_summary ?? 'Anomaly detected'}
                      </div>
                    </div>
                    <span className="text-xs text-muted-foreground shrink-0 mt-0.5">
                      {formatDistanceToNow(new Date(inc.opened_at), { addSuffix: true })}
                    </span>
                  </div>
                </Link>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
