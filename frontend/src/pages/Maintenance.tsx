import React, { useState } from 'react';
import { toast } from '@/lib/toast';
import {
  useMaintenanceWindows,
  useCreateMaintenanceWindow,
  useUpdateMaintenanceWindow,
  useDeleteMaintenanceWindow,
  useServices,
} from '../hooks/useApi';
import { useVertical } from '../hooks/useVertical';
import { useAuth } from '../hooks/useAuth';
import { PageHeader } from '@/components/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from '@/components/ui/dialog';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import { format, isAfter, isBefore, parseISO } from 'date-fns';
import { Plus, Trash2, Power, PowerOff } from 'lucide-react';
import type { MaintenanceWindow } from '../types';

const CAN_WRITE = new Set(['OWNER', 'ADMIN']);

function windowStatus(w: MaintenanceWindow): 'active' | 'upcoming' | 'expired' {
  const now = new Date();
  const start = parseISO(w.starts_at);
  const end = parseISO(w.ends_at);
  if (!w.is_active) return 'expired';
  if (isBefore(now, start)) return 'upcoming';
  if (isAfter(now, end)) return 'expired';
  return 'active';
}

const STATUS_STYLES: Record<string, string> = {
  active: 'border-emerald-500/30 text-emerald-500',
  upcoming: 'border-amber-500/30 text-amber-500',
  expired: 'border-border text-muted-foreground',
};

function toLocalDatetimeValue(iso: string) {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function toUtcIso(localDatetime: string) {
  return new Date(localDatetime).toISOString();
}

interface FormState {
  name: string;
  scope: 'service' | 'org';
  service_id: string;
  starts_at: string;
  ends_at: string;
  recurrence: string;
}

const BLANK: FormState = {
  name: '',
  scope: 'service',
  service_id: '',
  starts_at: '',
  ends_at: '',
  recurrence: 'none',
};

export default function MaintenancePage() {
  const { user } = useAuth();
  const { activeVertical } = useVertical();
  const canWrite = user ? CAN_WRITE.has(user.role) : false;

  const { data, isLoading } = useMaintenanceWindows();
  const { data: servicesData } = useServices({ vertical_id: activeVertical?.id });
  const createWindow = useCreateMaintenanceWindow();
  const updateWindow = useUpdateMaintenanceWindow();
  const deleteWindow = useDeleteMaintenanceWindow();

  const windows: MaintenanceWindow[] = (data as any)?.data ?? [];
  const services = servicesData?.services ?? [];

  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState<FormState>(BLANK);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

  const setField = <K extends keyof FormState>(k: K, v: FormState[K]) =>
    setForm(f => ({ ...f, [k]: v }));

  async function handleCreate() {
    if (!form.name.trim() || !form.starts_at || !form.ends_at) {
      toast.error('Name, start, and end time are required.');
      return;
    }
    if (form.scope === 'service' && !form.service_id) {
      toast.error('Select a service or switch scope to org-wide.');
      return;
    }
    try {
      await createWindow.mutateAsync({
        name: form.name.trim(),
        service_id: form.scope === 'org' ? null : form.service_id,
        starts_at: toUtcIso(form.starts_at),
        ends_at: toUtcIso(form.ends_at),
        recurrence: form.recurrence === 'none' ? null : form.recurrence,
      });
      toast.success('Maintenance window scheduled');
      setShowCreate(false);
      setForm(BLANK);
    } catch (e: any) {
      toast.error(e.message ?? 'Failed to create window');
    }
  }

  async function handleToggleActive(w: MaintenanceWindow) {
    try {
      await updateWindow.mutateAsync({ id: w.id, is_active: !w.is_active });
      toast.success(w.is_active ? 'Window deactivated' : 'Window reactivated');
    } catch {
      toast.error('Failed to update window');
    }
  }

  async function handleDelete(id: string) {
    try {
      await deleteWindow.mutateAsync(id);
      toast.success('Window deleted');
    } catch {
      toast.error('Failed to delete window');
    } finally {
      setConfirmDelete(null);
    }
  }

  const serviceNameById = Object.fromEntries(services.map(s => [s.id, s.name]));

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Maintenance' }]}
        title="Maintenance Windows"
        description="Schedule downtime periods to suppress alerts during planned maintenance."
        actions={
          canWrite ? (
            <Button size="sm" onClick={() => setShowCreate(true)} className="flex items-center gap-1.5">
              <Plus size={14} />
              Schedule Downtime
            </Button>
          ) : undefined
        }
      />

      {isLoading ? (
        <div className="space-y-2">
          {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-16 rounded-xl" />)}
        </div>
      ) : windows.length === 0 ? (
        <div className="border border-dashed border-border rounded-xl py-20 text-center bg-card space-y-2">
          <p className="text-sm font-medium text-foreground">No maintenance windows</p>
          <p className="text-xs text-muted-foreground">
            Schedule a window to suppress alerts during planned deployments or downtime.
          </p>
          {canWrite && (
            <button
              type="button"
              onClick={() => setShowCreate(true)}
              className="text-xs text-primary hover:underline font-medium"
            >
              Schedule first window →
            </button>
          )}
        </div>
      ) : (
        <div className="rounded-xl border border-border overflow-hidden bg-card divide-y divide-border">
          {windows.map(w => {
            const status = windowStatus(w);
            const svcName = w.service_id ? (serviceNameById[w.service_id] ?? w.service_id) : null;
            return (
              <div key={w.id} className="flex items-center gap-4 px-5 py-4 group">
                <div className="flex-1 min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-medium text-sm">{w.name}</span>
                    <Badge variant="outline" className={cn('text-xs', STATUS_STYLES[status])}>
                      {status}
                    </Badge>
                    {w.recurrence && (
                      <Badge variant="outline" className="text-xs border-violet-500/30 text-violet-500">
                        {w.recurrence}
                      </Badge>
                    )}
                  </div>
                  <div className="flex items-center gap-3 text-xs text-muted-foreground flex-wrap">
                    <span>
                      {format(parseISO(w.starts_at), 'MMM d, HH:mm')} – {format(parseISO(w.ends_at), 'MMM d, HH:mm')}
                    </span>
                    <span className="text-border">·</span>
                    <span>{svcName ? `Service: ${svcName}` : 'Org-wide'}</span>
                  </div>
                </div>

                {canWrite && (
                  <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity shrink-0">
                    <button
                      type="button"
                      title={w.is_active ? 'Deactivate' : 'Reactivate'}
                      onClick={() => handleToggleActive(w)}
                      className="p-1.5 rounded text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
                    >
                      {w.is_active ? <PowerOff size={13} /> : <Power size={13} />}
                    </button>
                    {confirmDelete === w.id ? (
                      <div className="flex items-center gap-2 ml-1">
                        <span className="text-xs text-muted-foreground">Delete?</span>
                        <button
                          type="button"
                          onClick={() => handleDelete(w.id)}
                          className="text-xs font-medium text-destructive hover:underline"
                        >
                          Yes
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDelete(null)}
                          className="text-xs text-muted-foreground hover:text-foreground"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmDelete(w.id)}
                        className="p-1.5 rounded text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors"
                      >
                        <Trash2 size={13} />
                      </button>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <Dialog open={showCreate} onOpenChange={open => { setShowCreate(open); if (!open) setForm(BLANK); }}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Schedule Maintenance Window</DialogTitle>
          </DialogHeader>

          <div className="space-y-4 py-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Name</label>
              <Input
                placeholder="e.g. Deploy v2.4, DB migration"
                value={form.name}
                onChange={e => setField('name', e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Scope</label>
              <Select value={form.scope} onValueChange={v => setField('scope', v as 'service' | 'org')}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="service">Specific service</SelectItem>
                  <SelectItem value="org">Entire org (all services)</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {form.scope === 'service' && (
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Service</label>
                <Select value={form.service_id} onValueChange={v => setField('service_id', v)}>
                  <SelectTrigger>
                    <SelectValue placeholder="Select a service…" />
                  </SelectTrigger>
                  <SelectContent>
                    {services.map(s => (
                      <SelectItem key={s.id} value={s.id}>{s.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Starts at</label>
                <Input
                  type="datetime-local"
                  value={form.starts_at}
                  onChange={e => setField('starts_at', e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Ends at</label>
                <Input
                  type="datetime-local"
                  value={form.ends_at}
                  onChange={e => setField('ends_at', e.target.value)}
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Recurrence</label>
              <Select value={form.recurrence} onValueChange={v => setField('recurrence', v)}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">One-off</SelectItem>
                  <SelectItem value="daily">Daily</SelectItem>
                  <SelectItem value="weekly">Weekly</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          <DialogFooter>
            <Button variant="outline" onClick={() => { setShowCreate(false); setForm(BLANK); }}>
              Cancel
            </Button>
            <Button onClick={handleCreate} disabled={createWindow.isPending}>
              {createWindow.isPending ? 'Scheduling…' : 'Schedule'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
