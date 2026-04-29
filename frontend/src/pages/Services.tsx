import React, { useState } from 'react';
import { toast } from '@/lib/toast';
import {
  useServices, useDeleteService,
  usePendingRequests, useApproveRequest, useRejectRequest,
} from '../hooks/useApi';
import { useVertical } from '../hooks/useVertical';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { PageHeader } from '@/components/PageHeader';
import { formatDistanceToNow } from 'date-fns';
import { cn } from '@/lib/utils';
import { Trash2, Clock, CheckCircle, XCircle, ChevronDown } from 'lucide-react';

type Tab = 'services' | 'requests';

function StatusDot({ status }: { status: string }) {
  return (
    <span className={cn(
      'inline-block w-2 h-2 rounded-full shrink-0',
      status === 'healthy' ? 'bg-emerald-500' : status === 'degraded' ? 'bg-amber-500' : 'bg-red-500'
    )} />
  );
}

const SENSITIVITY_COLOR: Record<string, string> = {
  HIGH: 'border-red-500/30 text-red-500',
  MEDIUM: 'border-amber-500/30 text-amber-500',
  LOW: 'border-blue-500/30 text-blue-500',
};

export default function ServicesPage() {
  const { activeVertical } = useVertical();
  const [tab, setTab] = useState<Tab>('services');
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [approving, setApproving] = useState<string | null>(null);

  const { data: servicesData, isLoading: svcLoading } = useServices({ vertical_id: activeVertical?.id });
  const deleteService = useDeleteService();

  const { data: pendingRequests = [], isLoading: reqLoading } = usePendingRequests(activeVertical?.id, 'PENDING');
  const approveRequest = useApproveRequest(activeVertical?.id ?? '');
  const rejectRequest = useRejectRequest(activeVertical?.id ?? '');

  const services = servicesData?.services ?? [];
  const pendingCount = pendingRequests.length;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Services' }]}
        title={`${activeVertical?.name ?? ''} Services`}
        description="Services auto-register from your OTel data. Approve or reject pending requests below."
      />

      {/* Tab switcher */}
      <div className="flex items-center gap-1 border-b border-border">
        {(['services', 'requests'] as Tab[]).map(t => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={cn(
              'flex items-center gap-1.5 px-4 py-2 text-sm font-medium border-b-2 transition-colors -mb-px',
              tab === t
                ? 'border-primary text-primary'
                : 'border-transparent text-muted-foreground hover:text-foreground',
            )}
          >
            {t === 'services' ? 'Registered Services' : 'Service Requests'}
            {t === 'requests' && pendingCount > 0 && (
              <span className="flex items-center justify-center w-4 h-4 rounded-full bg-primary text-primary-foreground text-[9px] font-bold">
                {pendingCount}
              </span>
            )}
          </button>
        ))}
      </div>

      {tab === 'services' && (
        <>
          {/* Summary cards */}
          <div className="grid grid-cols-3 gap-4">
            <div className="rounded-xl border border-border bg-card p-5">
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-3">Total</p>
              <p className="text-3xl font-bold text-foreground">{services.length}</p>
              <p className="text-xs text-muted-foreground mt-1">registered</p>
            </div>
            <div className="rounded-xl border border-border bg-card p-5">
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-3">Healthy</p>
              <p className="text-3xl font-bold text-emerald-500">
                {services.filter(s => s.status === 'healthy').length}
              </p>
              <p className="text-xs text-muted-foreground mt-1">no open incidents</p>
            </div>
            <div className="rounded-xl border border-border bg-card p-5">
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-3">Needs Attention</p>
              <p className={cn('text-3xl font-bold',
                services.some(s => s.status !== 'healthy') ? 'text-destructive' : 'text-emerald-500')}>
                {services.filter(s => s.status !== 'healthy').length}
              </p>
              <p className="text-xs text-muted-foreground mt-1">with open incidents</p>
            </div>
          </div>

          {svcLoading ? (
            <div className="space-y-2">
              {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}
            </div>
          ) : services.length === 0 ? (
            <div className="border border-dashed border-border rounded-xl py-20 text-center bg-card space-y-3">
              <p className="text-sm font-medium text-foreground">No services in {activeVertical?.name ?? 'this vertical'} yet</p>
              <p className="text-xs text-muted-foreground max-w-sm mx-auto">
                Send OTel data with <code className="text-xs bg-muted px-1 rounded">service.namespace={activeVertical?.name}</code> and
                services will appear here after approval.
              </p>
              <a href="/setup" className="inline-flex items-center gap-1 text-xs text-primary hover:underline font-medium">
                View setup guide →
              </a>
            </div>
          ) : (
            <div className="rounded-xl border border-border overflow-hidden bg-card">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Name</TableHead>
                    <TableHead>Environment</TableHead>
                    <TableHead>Sensitivity</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Open Incidents</TableHead>
                    <TableHead>Last seen</TableHead>
                    <TableHead />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {services.map(svc => (
                    <TableRow key={svc.id} className="group">
                      <TableCell>
                        <div>
                          <div className="font-medium text-sm">{svc.name}</div>
                          {svc.description && (
                            <div className="text-xs text-muted-foreground mt-0.5 line-clamp-1 max-w-xs">{svc.description}</div>
                          )}
                        </div>
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline" className={cn('text-xs',
                          svc.environment === 'production' ? 'border-red-500/30 text-red-500' :
                          svc.environment === 'staging' ? 'border-amber-500/30 text-amber-500' :
                          'border-blue-500/30 text-blue-500'
                        )}>
                          {svc.environment}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline" className={cn('text-xs', SENSITIVITY_COLOR[svc.sensitivity] ?? '')}>
                          {svc.sensitivity}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <StatusDot status={svc.status ?? 'healthy'} />
                          <span className="text-xs capitalize text-muted-foreground">{svc.status ?? 'healthy'}</span>
                        </div>
                      </TableCell>
                      <TableCell>
                        {(svc.open_incident_count ?? 0) > 0
                          ? <span className="text-sm font-semibold text-destructive">{svc.open_incident_count}</span>
                          : <span className="text-sm text-muted-foreground">0</span>
                        }
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {svc.last_seen_at
                          ? formatDistanceToNow(new Date(svc.last_seen_at), { addSuffix: true })
                          : <span className="text-muted-foreground/50">Never</span>}
                      </TableCell>
                      <TableCell className="text-right w-32">
                        {confirmDelete === svc.id ? (
                          <div className="flex items-center justify-end gap-2">
                            <span className="text-xs text-muted-foreground">Delete?</span>
                            <button
                              type="button"
                              disabled={deleteService.isPending}
                              onClick={async () => {
                                try {
                                  await deleteService.mutateAsync(svc.id);
                                  toast.success(`"${svc.name}" deleted`);
                                } catch {
                                  toast.error('Failed to delete service');
                                } finally {
                                  setConfirmDelete(null);
                                }
                              }}
                              className="text-xs font-medium text-destructive hover:underline disabled:opacity-50"
                            >
                              Yes, delete
                            </button>
                            <button
                              type="button"
                              aria-label="Cancel delete"
                              onClick={() => setConfirmDelete(null)}
                              className="text-xs text-muted-foreground hover:text-foreground"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmDelete(svc.id)}
                            className="p-1.5 rounded text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors opacity-0 group-hover:opacity-100"
                          >
                            <Trash2 size={13} />
                          </button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </>
      )}

      {tab === 'requests' && (
        <div className="space-y-4">
          {reqLoading ? (
            <div className="space-y-2">
              {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-20 rounded-lg" />)}
            </div>
          ) : pendingRequests.length === 0 ? (
            <div className="border border-dashed border-border rounded-xl py-16 text-center bg-card">
              <CheckCircle size={24} className="text-emerald-500 mx-auto mb-2" />
              <p className="text-sm font-medium">No pending service requests</p>
              <p className="text-xs text-muted-foreground mt-1">
                New services discovered from OTel data will appear here for approval.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {pendingRequests.map(req => (
                <div key={req.id} className="rounded-xl border border-border bg-card p-4">
                  <div className="flex items-start justify-between gap-4">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 mb-1">
                        <Clock size={13} className="text-amber-500 shrink-0" />
                        <span className="font-medium text-sm">{req.service_name}</span>
                        <Badge variant="outline" className={cn('text-xs', SENSITIVITY_COLOR[req.service_sensitivity] ?? '')}>
                          {req.service_sensitivity}
                        </Badge>
                      </div>
                      <p className="text-xs text-muted-foreground mb-1">
                        Namespace: <span className="font-mono">{req.service_namespace}</span>
                        {req.service_description && <> · {req.service_description}</>}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {req.buffered_event_count} event{req.buffered_event_count !== 1 ? 's' : ''} buffered ·{' '}
                        expires {formatDistanceToNow(new Date(req.buffer_expires_at), { addSuffix: true })}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        disabled={rejectRequest.isPending && approving === req.id}
                        onClick={async () => {
                          setApproving(req.id);
                          try {
                            await rejectRequest.mutateAsync(req.id);
                            toast.info(`"${req.service_name}" rejected`);
                          } catch {
                            toast.error('Failed to reject request');
                          } finally {
                            setApproving(null);
                          }
                        }}
                        className="flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs font-medium text-muted-foreground border border-border hover:text-destructive hover:border-destructive/30 transition-colors disabled:opacity-50"
                      >
                        <XCircle size={12} />
                        Reject
                      </button>
                      <button
                        type="button"
                        disabled={approveRequest.isPending && approving === req.id}
                        onClick={async () => {
                          setApproving(req.id);
                          try {
                            const result = await approveRequest.mutateAsync({ requestId: req.id }) as any;
                            toast.success(`"${req.service_name}" approved — ${result.replayed_events} events replayed`);
                          } catch {
                            toast.error('Failed to approve request');
                          } finally {
                            setApproving(null);
                          }
                        }}
                        className="flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs font-medium bg-primary text-primary-foreground hover:bg-primary/90 transition-colors disabled:opacity-50"
                      >
                        <CheckCircle size={12} />
                        Approve
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
