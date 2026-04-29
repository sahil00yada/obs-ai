import React, { useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { toast } from '@/lib/toast';
import { useIncident, useSubmitFeedback, useUpdateIncidentStatus, useTriggerRca } from '../hooks/useApi';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { PageHeader } from '@/components/PageHeader';
import { formatDateFull, formatRelative } from '@/lib/utils';
import { useTz } from '../hooks/useVertical';
import { CheckCircle, XCircle, Wrench, ChevronLeft, RefreshCw, Sparkles } from 'lucide-react';

function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const color = pct >= 70 ? 'bg-emerald-500' : pct >= 40 ? 'bg-amber-500' : 'bg-red-500';
  const barRef = React.useRef<HTMLDivElement>(null);

  React.useLayoutEffect(() => {
    if (barRef.current) barRef.current.style.width = `${pct}%`;
  }, [pct]);

  return (
    <div className="flex items-center gap-2">
      <div className="flex-1 h-1.5 bg-muted rounded-full overflow-hidden">
        <div ref={barRef} className={`h-full ${color} rounded-full transition-all duration-300`} />
      </div>
      <span className="text-xs text-muted-foreground w-10 text-right tabular-nums">{pct}%</span>
    </div>
  );
}

function SeverityBadge({ s }: { s: string }) {
  const v = s?.toUpperCase();
  if (v === 'P1') return <Badge variant="destructive">P1 — Critical</Badge>;
  if (v === 'P2') return <Badge variant="destructive" className="bg-orange-500/10 text-orange-500 border-orange-500/20">P2 — High</Badge>;
  if (v === 'P3') return <Badge variant="warning">P3 — Medium</Badge>;
  return <Badge variant="secondary">{s}</Badge>;
}

function StatusBadge({ s }: { s: string }) {
  const v = s?.toUpperCase();
  if (v === 'OPEN') return <Badge variant="destructive">Open</Badge>;
  if (v === 'INVESTIGATING') return <Badge variant="warning">Investigating</Badge>;
  if (v === 'RESOLVED') return <Badge variant="success">Resolved</Badge>;
  return <Badge variant="secondary">{s.replace('_', ' ')}</Badge>;
}

export default function IncidentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { data: inc, isLoading } = useIncident(id ?? null);
  const tz = useTz();
  const submitFeedback = useSubmitFeedback();
  const updateStatus = useUpdateIncidentStatus();

  const [fixedNote, setFixedNote] = useState('');
  const [showFixedDialog, setShowFixedDialog] = useState(false);
  const [feedbackDone, setFeedbackDone] = useState(false);
  const triggerRca = useTriggerRca();
  const rcaInProgress = inc?.llm_summary?.endsWith('…') ?? false;

  async function handleReanalyze() {
    if (!id) return;
    try {
      await triggerRca.mutateAsync(id);
      toast.success('RCA started', { description: 'Analysis will complete in ~15 seconds.' });
    } catch {
      toast.error('Failed to trigger RCA');
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-4 max-w-5xl">
        <Skeleton className="h-6 w-48" />
        <Skeleton className="h-8 w-96" />
        <div className="grid grid-cols-2 gap-5">
          <Skeleton className="h-48 rounded-xl" />
          <Skeleton className="h-48 rounded-xl" />
        </div>
      </div>
    );
  }

  if (!inc) {
    return (
      <div className="text-center py-20 text-muted-foreground">
        <p className="text-sm">Incident not found.</p>
        <Button variant="ghost" size="sm" className="mt-4" onClick={() => navigate('/incidents')}>
          ← Back to incidents
        </Button>
      </div>
    );
  }

  async function sendFeedback(action: 'CONFIRMED' | 'DISMISSED' | 'FIXED', rootCause?: string) {
    if (!id) return;
    try {
      await submitFeedback.mutateAsync({ id, feedback: { action, actual_root_cause: rootCause } });
      setFeedbackDone(true);
      if (action === 'FIXED') {
        await updateStatus.mutateAsync({ id, status: 'RESOLVED' });
        toast.success('Incident resolved', { description: 'Feedback recorded and status updated.' });
      } else {
        toast.success('Feedback recorded', { description: `Diagnosis marked as ${action.toLowerCase()}.` });
      }
    } catch {
      toast.error('Failed to submit feedback');
    }
  }

  async function handleStatusChange(status: string) {
    if (!id) return;
    try {
      await updateStatus.mutateAsync({ id, status });
      toast.success(`Status updated to ${status.toLowerCase().replace('_', ' ')}`);
    } catch {
      toast.error('Failed to update status');
    }
  }

  const causes = inc.ranked_causes ?? [];
  const signals = inc.correlated_signals;
  const code = inc.code_context;

  return (
    <div className="space-y-5 max-w-5xl">
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/' },
          { label: 'Incidents', href: '/incidents' },
          { label: `#${inc.id.slice(0, 8)}` },
        ]}
        title={inc.service_name ?? inc.service_id.slice(0, 12)}
        actions={
          <button type="button" onClick={() => navigate('/incidents')}
            className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground transition-colors">
            <ChevronLeft size={13} /> Back
          </button>
        }
      />

      {/* Meta row */}
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge s={inc.severity} />
        <StatusBadge s={inc.status} />
        <span className="text-xs text-muted-foreground">
          Opened {formatDateFull(inc.opened_at, tz)}
        </span>
        {inc.resolved_at && (
          <span className="text-xs text-muted-foreground">
            · Resolved {formatRelative(inc.resolved_at, tz)}
            {inc.mttr_minutes != null && ` · MTTR ${Math.round(inc.mttr_minutes)}m`}
          </span>
        )}
        <code className="ml-auto text-[10px] font-mono text-muted-foreground bg-muted rounded px-2 py-0.5">
          {inc.id}
        </code>
      </div>

      {/* Two-column layout */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Left: LLM analysis + feedback */}
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <CardTitle className="flex items-center gap-2">
                  <Sparkles size={14} className="text-primary" />
                  AI Summary
                </CardTitle>
                <Button
                  size="sm"
                  variant="ghost"
                  className="gap-1.5 text-xs"
                  onClick={handleReanalyze}
                  disabled={triggerRca.isPending || rcaInProgress}
                >
                  <RefreshCw size={11} className={rcaInProgress ? 'animate-spin' : ''} />
                  {rcaInProgress ? 'Analyzing…' : 'Re-analyze'}
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {inc.llm_summary ? (
                <p className="text-sm text-foreground leading-relaxed">
                  {inc.llm_summary.replace(/ RCA in progress…$/, '')}
                  {rcaInProgress && <span className="text-muted-foreground italic"> — RCA in progress…</span>}
                </p>
              ) : (
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <RefreshCw size={13} />
                  Click "Re-analyze" to run AI root cause analysis on this incident.
                </div>
              )}
            </CardContent>
          </Card>

          {causes.length > 0 && (
            <Card>
              <CardHeader><CardTitle>Ranked causes</CardTitle></CardHeader>
              <CardContent className="space-y-5">
                {causes.map((cause: any, i: number) => (
                  <div key={i} className="space-y-1.5">
                    <div className="text-sm font-medium text-foreground">
                      {i + 1}. {cause.cause}
                    </div>
                    <ConfidenceBar value={cause.confidence} />
                    <p className="text-xs text-muted-foreground leading-relaxed">{cause.evidence}</p>
                    {cause.fix_command && (
                      <code className="block text-xs bg-muted rounded-md px-3 py-2 font-mono text-emerald-600 dark:text-emerald-400 mt-1.5 break-all">
                        $ {cause.fix_command}
                      </code>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          {/* Feedback */}
          {inc.status?.toUpperCase() === 'OPEN' && !feedbackDone && (
            <Card>
              <CardHeader><CardTitle>Feedback</CardTitle></CardHeader>
              <CardContent className="space-y-3">
                <p className="text-xs text-muted-foreground">
                  Help the AI improve by confirming or dismissing this diagnosis.
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline"
                    className="border-emerald-500/40 text-emerald-600 dark:text-emerald-400 hover:bg-emerald-500/10 gap-1.5"
                    onClick={() => sendFeedback('CONFIRMED')}
                    loading={submitFeedback.isPending}>
                    <CheckCircle size={13} /> Confirm
                  </Button>
                  <Button size="sm" variant="outline"
                    className="text-muted-foreground gap-1.5"
                    onClick={() => sendFeedback('DISMISSED')}
                    loading={submitFeedback.isPending}>
                    <XCircle size={13} /> Dismiss
                  </Button>
                  <Button size="sm" variant="outline"
                    className="border-blue-500/40 text-blue-600 dark:text-blue-400 hover:bg-blue-500/10 gap-1.5"
                    onClick={() => setShowFixedDialog(true)}>
                    <Wrench size={13} /> I Fixed It
                  </Button>
                </div>

                {showFixedDialog && (
                  <div className="space-y-2 pt-1">
                    <textarea
                      className="w-full text-xs bg-muted rounded-md border border-border px-3 py-2 text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring resize-none"
                      rows={3}
                      placeholder="Describe what you fixed (optional)…"
                      value={fixedNote}
                      onChange={e => setFixedNote(e.target.value)}
                    />
                    <div className="flex gap-2">
                      <Button size="sm" onClick={() => sendFeedback('FIXED', fixedNote)} loading={submitFeedback.isPending}>
                        Submit &amp; Resolve
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setShowFixedDialog(false)}>Cancel</Button>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </div>

        {/* Right: context + actions */}
        <div className="space-y-4">
          {signals && (
            <Card>
              <CardHeader><CardTitle>Correlated signals</CardTitle></CardHeader>
              <CardContent className="space-y-2">
                {Object.entries(signals).map(([k, v]) => (
                  <div key={k} className="flex items-start justify-between gap-3 text-xs">
                    <span className="text-muted-foreground capitalize shrink-0">{k.replace(/_/g, ' ')}</span>
                    <span className="text-foreground font-mono text-right break-all">{String(v)}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          {code && (
            <Card>
              <CardHeader><CardTitle>Fix recommendation</CardTitle></CardHeader>
              <CardContent className="space-y-3">
                {code.fix_recommendation && (
                  <p className="text-sm text-foreground leading-relaxed">{code.fix_recommendation}</p>
                )}
                {Array.isArray(code.immediate_actions) && code.immediate_actions.length > 0 && (
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Immediate actions</p>
                    <ul className="space-y-1">
                      {code.immediate_actions.map((a: string, i: number) => (
                        <li key={i} className="flex items-start gap-2 text-xs text-foreground">
                          <span className="text-primary mt-0.5">→</span>
                          <span>{a}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {Array.isArray(code.likely_files) && code.likely_files.length > 0 && (
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Likely files</p>
                    <div className="flex flex-wrap gap-1">
                      {code.likely_files.map((f: string, i: number) => (
                        <code key={i} className="text-[10px] bg-muted rounded px-1.5 py-0.5 font-mono text-foreground">{f}</code>
                      ))}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {/* Status actions */}
          {['OPEN', 'INVESTIGATING'].includes(inc.status?.toUpperCase()) && (
            <Card>
              <CardHeader><CardTitle>Actions</CardTitle></CardHeader>
              <CardContent className="flex flex-wrap gap-2">
                {inc.status?.toUpperCase() === 'OPEN' && (
                  <Button size="sm" variant="outline"
                    onClick={() => handleStatusChange('INVESTIGATING')}
                    loading={updateStatus.isPending}>
                    Mark Investigating
                  </Button>
                )}
                <Button size="sm" variant="secondary"
                  onClick={() => handleStatusChange('RESOLVED')}
                  loading={updateStatus.isPending}>
                  Resolve
                </Button>
                <Button size="sm" variant="ghost"
                  onClick={() => handleStatusChange('FALSE_POSITIVE')}
                  loading={updateStatus.isPending}>
                  False Positive
                </Button>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
