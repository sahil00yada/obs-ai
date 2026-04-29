import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useIncidents } from '../hooks/useApi';
import { useVertical, useTz } from '../hooks/useVertical';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { PageHeader } from '@/components/PageHeader';
import { cn } from '@/lib/utils';
import { formatRelative } from '@/lib/utils';
import { RefreshCw, ChevronRight } from 'lucide-react';
import type { Incident } from '../types';

const STATUS_FILTERS = ['all', 'OPEN', 'INVESTIGATING', 'RESOLVED', 'FALSE_POSITIVE'] as const;

function severityBadge(s: string) {
  const v = s?.toUpperCase();
  if (v === 'P1') return <Badge variant="destructive">P1</Badge>;
  if (v === 'P2') return <Badge variant="destructive" className="bg-orange-500/10 text-orange-500 border-orange-500/20">P2</Badge>;
  if (v === 'P3') return <Badge variant="warning">P3</Badge>;
  return <Badge variant="secondary">{s}</Badge>;
}

function statusBadge(s: string) {
  const v = s?.toUpperCase();
  if (v === 'OPEN') return <Badge variant="destructive">Open</Badge>;
  if (v === 'INVESTIGATING') return <Badge variant="warning">Investigating</Badge>;
  if (v === 'RESOLVED') return <Badge variant="success">Resolved</Badge>;
  return <Badge variant="secondary">{s.replace('_', ' ')}</Badge>;
}

export default function IncidentsPage() {
  const { activeVertical } = useVertical();
  const tz = useTz();
  const [serviceFilter, setServiceFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [offset, setOffset] = useState(0);
  const LIMIT = 20;

  // "OPEN" tab shows both OPEN and INVESTIGATING (both are unresolved)
  const apiStatus = statusFilter === 'OPEN' ? undefined : statusFilter !== 'all' ? statusFilter : undefined;

  const { data, isLoading, refetch, isFetching } = useIncidents({
    vertical_id: activeVertical?.id,
    status: apiStatus,
    limit: LIMIT,
    offset,
  });

  const incidents = (data?.incidents ?? []).filter(i => {
    const matchesService = serviceFilter ? i.service_name?.toLowerCase().includes(serviceFilter.toLowerCase()) : true;
    const matchesStatus = statusFilter === 'OPEN'
      ? ['OPEN', 'INVESTIGATING'].includes(i.status?.toUpperCase())
      : true;
    return matchesService && matchesStatus;
  });
  const total = data?.total ?? 0;

  return (
    <div className="space-y-5">
      <PageHeader
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Incidents' }]}
        title="Incidents"
        description={`${total} total detected`}
        actions={
          <Button variant="outline" size="sm" onClick={() => refetch()} loading={isFetching}>
            <RefreshCw size={13} />
            Refresh
          </Button>
        }
      />

      {/* Filters */}
      <div className="flex flex-wrap gap-2 items-center">
        <Input
          placeholder="Filter by service…"
          value={serviceFilter}
          onChange={e => setServiceFilter(e.target.value)}
          className="w-48"
        />
        <div className="flex gap-1">
          {STATUS_FILTERS.map(s => (
            <button
              key={s}
              type="button"
              onClick={() => { setStatusFilter(s); setOffset(0); }}
              className={cn(
                'px-3 py-1.5 rounded-md text-xs font-medium border transition-colors',
                statusFilter === s
                  ? 'border-primary bg-primary/10 text-primary'
                  : 'border-border bg-transparent text-muted-foreground hover:bg-accent hover:text-foreground'
              )}
            >
              {s === 'all' ? 'All' : s.replace('_', ' ').toLowerCase().replace(/^\w/, c => c.toUpperCase())}
            </button>
          ))}
        </div>
      </div>

      {/* Table */}
      {isLoading && !data ? (
        <div className="space-y-2">
          {[...Array(6)].map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}
        </div>
      ) : incidents.length === 0 ? (
        <div className="border border-border rounded-xl py-16 text-center bg-card">
          <p className="text-sm text-muted-foreground">
            No incidents {statusFilter !== 'all' ? `with status "${statusFilter.toLowerCase()}"` : ''} found.
          </p>
          <p className="text-xs text-muted-foreground mt-1.5">Start sending telemetry to detect anomalies automatically.</p>
        </div>
      ) : (
        <div className="rounded-xl border border-border overflow-hidden bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Service</TableHead>
                <TableHead>Severity</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="max-w-xs">Summary</TableHead>
                <TableHead>Opened</TableHead>
                <TableHead>MTTR</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {incidents.map(inc => (
                <TableRow key={inc.id} className="group">
                  <TableCell className="font-medium text-sm">{inc.service_name ?? inc.service_id.slice(0, 8)}</TableCell>
                  <TableCell>{severityBadge(inc.severity)}</TableCell>
                  <TableCell>{statusBadge(inc.status)}</TableCell>
                  <TableCell className="max-w-xs">
                    <span className="text-xs text-muted-foreground line-clamp-1">
                      {inc.llm_summary ?? 'Anomaly detected'}
                    </span>
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                    {formatRelative(inc.opened_at, tz)}
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {inc.mttr_minutes != null ? `${Math.round(inc.mttr_minutes)}m` : '—'}
                  </TableCell>
                  <TableCell>
                    <Link to={`/incidents/${inc.id}`}>
                      <Button variant="ghost" size="sm" className="gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                        View <ChevronRight size={13} />
                      </Button>
                    </Link>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      {/* Pagination */}
      {total > LIMIT && (
        <div className="flex items-center justify-between pt-1">
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(o => Math.max(0, o - LIMIT))}>
            ← Previous
          </Button>
          <span className="text-xs text-muted-foreground">
            {offset + 1}–{Math.min(offset + LIMIT, total)} of {total}
          </span>
          <Button variant="outline" size="sm" disabled={offset + LIMIT >= total} onClick={() => setOffset(o => o + LIMIT)}>
            Next →
          </Button>
        </div>
      )}
    </div>
  );
}
