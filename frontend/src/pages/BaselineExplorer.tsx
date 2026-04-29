import React, { useState } from 'react';
import { useServices, useBaselines } from '../hooks/useApi';
import { useVertical } from '../hooks/useVertical';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { PageHeader } from '@/components/PageHeader';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend } from 'recharts';

const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

const selectCls = "flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring text-foreground";

export default function BaselineExplorerPage() {
  const { activeVertical } = useVertical();
  const { data: servicesData } = useServices({ vertical_id: activeVertical?.id });
  const services = servicesData?.services ?? [];

  const [serviceId, setServiceId] = useState('');
  const [metricName, setMetricName] = useState('');

  const { data, isLoading } = useBaselines(activeVertical?.id, serviceId || undefined, metricName || undefined);
  const baselines = data?.baselines ?? [];

  const chartData = React.useMemo(() => {
    if (!baselines.length) return [];
    const byHour: Record<number, { hour: number; p50: number[]; p95: number[] }> = {};
    for (const row of baselines) {
      if (!byHour[row.hour]) byHour[row.hour] = { hour: row.hour, p50: [], p95: [] };
      byHour[row.hour].p50.push(row.p50);
      byHour[row.hour].p95.push(row.p95);
    }
    return Object.values(byHour)
      .sort((a, b) => a.hour - b.hour)
      .map(h => ({
        hour: `${String(h.hour).padStart(2, '0')}:00`,
        p50: parseFloat((h.p50.reduce((s, v) => s + v, 0) / h.p50.length).toFixed(4)),
        p95: parseFloat((h.p95.reduce((s, v) => s + v, 0) / h.p95.length).toFixed(4)),
      }));
  }, [baselines]);

  const metrics = Array.from(new Set(baselines.map(b => b.metric_name)));

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Baseline Explorer' }]}
        title="Baseline Explorer"
        description="Inspect seasonal baseline profiles per service and metric"
      />

      {/* Pickers */}
      <Card>
        <CardHeader><CardTitle>Select service &amp; metric</CardTitle></CardHeader>
        <CardContent className="flex flex-wrap gap-4">
          <div className="space-y-1.5 min-w-52">
            <label className="text-xs font-medium text-muted-foreground">Service</label>
            <select aria-label="Service" value={serviceId}
              onChange={e => { setServiceId(e.target.value); setMetricName(''); }}
              className={selectCls}>
              <option value="">Select service…</option>
              {services.map(s => (
                <option key={s.id} value={s.id}>{s.name} ({s.environment})</option>
              ))}
            </select>
          </div>
          {serviceId && metrics.length > 0 && (
            <div className="space-y-1.5 min-w-52">
              <label className="text-xs font-medium text-muted-foreground">Metric</label>
              <select aria-label="Metric" value={metricName} onChange={e => setMetricName(e.target.value)}
                className={selectCls}>
                <option value="">All metrics</option>
                {metrics.map(m => <option key={m} value={m}>{m}</option>)}
              </select>
            </div>
          )}
        </CardContent>
      </Card>

      {isLoading ? (
        <div className="space-y-4">
          <Skeleton className="h-56 rounded-xl" />
          <Skeleton className="h-64 rounded-xl" />
        </div>
      ) : !serviceId ? (
        <div className="border border-border rounded-xl py-16 text-center bg-card">
          <p className="text-sm text-muted-foreground">Select a service to explore its baseline profiles.</p>
        </div>
      ) : baselines.length === 0 ? (
        <div className="border border-border rounded-xl py-16 text-center bg-card">
          <p className="text-sm text-muted-foreground">No baseline data yet for this service.</p>
          <p className="text-xs text-muted-foreground mt-1.5">
            Baselines are built nightly from 28 days of metric windows.
          </p>
        </div>
      ) : (
        <>
          {chartData.length > 1 && (
            <Card>
              <CardHeader>
                <CardTitle>
                  {metricName ? `${metricName} — ` : ''}Hourly baseline (avg across weekdays)
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 2, right: 4, left: -16, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
                      <XAxis dataKey="hour" tick={{ fontSize: 10, fill: 'hsl(var(--muted-foreground))' }} tickLine={false} axisLine={false} />
                      <YAxis tick={{ fontSize: 10, fill: 'hsl(var(--muted-foreground))' }} tickLine={false} axisLine={false} />
                      <Tooltip
                        contentStyle={{ background: 'hsl(var(--card))', border: '1px solid hsl(var(--border))', borderRadius: 8, fontSize: 12 }}
                      />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line type="monotone" dataKey="p50" stroke="hsl(var(--primary))" strokeWidth={2} dot={false} name="P50" />
                      <Line type="monotone" dataKey="p95" stroke="hsl(var(--destructive))" strokeWidth={2} dot={false} name="P95" strokeDasharray="4 2" />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Baseline values <span className="text-muted-foreground font-normal">({baselines.length} rows)</span></CardTitle>
            </CardHeader>
            <CardContent className="p-0">
              <div className="max-h-96 overflow-auto scrollbar-thin">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Metric</TableHead>
                      <TableHead>Day</TableHead>
                      <TableHead>Hour</TableHead>
                      <TableHead>Bucket</TableHead>
                      <TableHead className="text-right">P50</TableHead>
                      <TableHead className="text-right">P95</TableHead>
                      <TableHead className="text-right">Std Dev</TableHead>
                      <TableHead className="text-right">Samples</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {baselines.map(row => (
                      <TableRow key={row.id}>
                        <TableCell className="text-xs font-mono">{row.metric_name}</TableCell>
                        <TableCell className="text-xs">{DAYS[row.weekday]}</TableCell>
                        <TableCell className="text-xs tabular-nums">{String(row.hour).padStart(2, '0')}:00</TableCell>
                        <TableCell className="text-xs text-muted-foreground tabular-nums">:{String(row.minute_bucket).padStart(2, '0')}</TableCell>
                        <TableCell className="text-xs text-right tabular-nums">{row.p50.toFixed(4)}</TableCell>
                        <TableCell className="text-xs text-right tabular-nums">{row.p95.toFixed(4)}</TableCell>
                        <TableCell className="text-xs text-right tabular-nums">{row.std_dev.toFixed(4)}</TableCell>
                        <TableCell className="text-xs text-right text-muted-foreground tabular-nums">{row.sample_count}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
