import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { toast } from '@/lib/toast';
import { useCommitReviews, useIntegrations, useConnectRepo, useDisconnectRepo, useSyncIntegration } from '../hooks/useApi';
import { useVertical } from '../hooks/useVertical';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { PageHeader } from '@/components/PageHeader';
import { cn } from '@/lib/utils';
import { formatDistanceToNow } from 'date-fns';
import { GitBranch, Plus, Trash2, RefreshCw, ChevronRight, X, Eye, EyeOff } from 'lucide-react';
import type { ReviewSeverity, VerticalIntegration } from '../types';

const SEVERITY_FILTERS = ['ALL', 'CRITICAL', 'WARNING', 'INFO', 'CLEAN'] as const;

function severityBadge(s: ReviewSeverity) {
  if (s === 'CRITICAL') return <Badge variant="destructive">Critical</Badge>;
  if (s === 'WARNING')  return <Badge variant="destructive" className="bg-orange-500/10 text-orange-500 border-orange-500/20">Warning</Badge>;
  if (s === 'INFO')     return <Badge variant="secondary">Info</Badge>;
  return <Badge variant="outline" className="border-emerald-500/30 text-emerald-600 dark:text-emerald-400">Clean</Badge>;
}

function ConnectRepoForm({ verticalId, onClose }: { verticalId: string; onClose: () => void }) {
  const connect = useConnectRepo(verticalId);
  const [repo, setRepo] = useState('');
  const [branch, setBranch] = useState('main');
  const [token, setToken] = useState('');
  const [showToken, setShowToken] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!repo.includes('/')) {
      toast.error('Repo must be in "owner/repo" format');
      return;
    }
    try {
      await connect.mutateAsync({ repo_full_name: repo, branch, access_token: token });
      toast.success(`Connected ${repo} (${branch})`, { description: 'Initial sync running in background.' });
      onClose();
    } catch (err: any) {
      toast.error(err?.message || 'Failed to connect repo');
    }
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle>Connect a GitHub repo</CardTitle>
          <button type="button" onClick={onClose} aria-label="Close" className="text-muted-foreground hover:text-foreground">
            <X size={15} />
          </button>
        </div>
        <p className="text-xs text-muted-foreground mt-1">
          Commits on this branch will be automatically reviewed by AI every 10 minutes.
          You can connect multiple repos and multiple branches per repo.
        </p>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Repository <span className="text-muted-foreground/60">(owner/repo)</span></label>
              <Input required value={repo} onChange={e => setRepo(e.target.value)} placeholder="acme/payment-service" autoFocus />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Branch to watch</label>
              <Input required value={branch} onChange={e => setBranch(e.target.value)} placeholder="main" />
            </div>
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-muted-foreground">
              GitHub Personal Access Token
              <span className="text-muted-foreground/60 ml-1">(needs repo read scope — stored encrypted)</span>
            </label>
            <div className="flex gap-2">
              <Input
                required
                type={showToken ? 'text' : 'password'}
                value={token}
                onChange={e => setToken(e.target.value)}
                placeholder="github_pat_…"
                className="flex-1 font-mono text-xs"
              />
              <button type="button" onClick={() => setShowToken(v => !v)}
                className="p-2 text-muted-foreground hover:text-foreground"
                aria-label={showToken ? 'Hide token' : 'Show token'}>
                {showToken ? <EyeOff size={14} /> : <Eye size={14} />}
              </button>
            </div>
            <p className="text-[11px] text-muted-foreground">
              Create one at github.com → Settings → Developer settings → Personal access tokens → Fine-grained tokens.
              Required scopes: <code className="bg-muted px-1 rounded font-mono">Contents: Read</code>
            </p>
          </div>
          <div className="flex gap-2 justify-end pt-1">
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>Cancel</Button>
            <Button type="submit" size="sm" loading={connect.isPending}>Connect repo</Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function IntegrationRow({ integration, verticalId }: { integration: VerticalIntegration; verticalId: string }) {
  const disconnect = useDisconnectRepo(verticalId);
  const sync = useSyncIntegration(verticalId);
  const [confirmDelete, setConfirmDelete] = useState(false);

  return (
    <div className="flex items-center gap-3 px-4 py-3 border-b border-border last:border-0 group">
      <GitBranch size={13} className="text-muted-foreground shrink-0" />
      <div className="flex-1 min-w-0">
        <span className="text-sm font-medium text-foreground">{integration.repo_full_name}</span>
        <span className="text-xs text-muted-foreground ml-2">/{integration.branch}</span>
      </div>
      <span className="text-[11px] text-muted-foreground shrink-0">
        {integration.last_synced_at
          ? `synced ${formatDistanceToNow(new Date(integration.last_synced_at), { addSuffix: true })}`
          : 'never synced'}
      </span>
      <button type="button" aria-label="Sync now"
        onClick={async () => {
          try {
            await sync.mutateAsync(integration.id);
            toast.success('Sync queued', { description: 'New commits will appear shortly.' });
          } catch { toast.error('Sync failed'); }
        }}
        className="p-1.5 text-muted-foreground hover:text-primary hover:bg-primary/10 rounded transition-colors opacity-0 group-hover:opacity-100">
        <RefreshCw size={12} className={sync.isPending ? 'animate-spin' : ''} />
      </button>
      {confirmDelete ? (
        <div className="flex items-center gap-2 text-xs">
          <span className="text-muted-foreground">Remove?</span>
          <button type="button" onClick={async () => {
            try { await disconnect.mutateAsync(integration.id); toast.success('Repo disconnected'); }
            catch { toast.error('Failed to disconnect'); }
          }} className="text-destructive font-medium hover:underline">Yes</button>
          <button type="button" onClick={() => setConfirmDelete(false)} className="text-muted-foreground hover:text-foreground">Cancel</button>
        </div>
      ) : (
        <button type="button" aria-label="Disconnect repo" onClick={() => setConfirmDelete(true)}
          className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded transition-colors opacity-0 group-hover:opacity-100">
          <Trash2 size={12} />
        </button>
      )}
    </div>
  );
}

export default function CommitReviewsPage() {
  const { activeVertical } = useVertical();
  const [severityFilter, setSeverityFilter] = useState<string>('ALL');
  const [showConnectForm, setShowConnectForm] = useState(false);

  const { data: reviews = [], isLoading } = useCommitReviews({
    vertical_id: activeVertical?.id,
    severity: severityFilter !== 'ALL' ? severityFilter : undefined,
  });
  const { data: integrations = [] } = useIntegrations(activeVertical?.id);

  const counts: Record<string, number> = { ALL: reviews.length };
  for (const r of reviews) counts[r.severity] = (counts[r.severity] ?? 0) + 1;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Code Reviews' }]}
        title={`${activeVertical?.name ?? ''} Code Reviews`}
        description="AI-powered commit analysis across all connected repos"
        actions={
          <Button size="sm" onClick={() => setShowConnectForm(v => !v)}>
            <Plus size={14} /> Connect repo
          </Button>
        }
      />

      {/* Connect repo form */}
      {showConnectForm && activeVertical && (
        <ConnectRepoForm verticalId={activeVertical.id} onClose={() => setShowConnectForm(false)} />
      )}

      {/* Connected repos */}
      {integrations.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Connected repos</CardTitle></CardHeader>
          <CardContent className="p-0">
            {integrations.map(i => (
              <IntegrationRow key={i.id} integration={i} verticalId={activeVertical!.id} />
            ))}
          </CardContent>
        </Card>
      )}

      {/* Severity filter tabs */}
      <div className="flex gap-1 bg-muted/50 rounded-lg p-1 w-fit">
        {SEVERITY_FILTERS.map(f => (
          <button key={f} type="button" onClick={() => setSeverityFilter(f)}
            className={cn(
              'px-3 py-1.5 rounded-md text-xs font-medium transition-colors',
              severityFilter === f
                ? 'bg-background text-foreground shadow-sm'
                : 'text-muted-foreground hover:text-foreground'
            )}>
            {f === 'ALL' ? `All (${counts.ALL ?? 0})` : `${f} (${counts[f] ?? 0})`}
          </button>
        ))}
      </div>

      {/* Reviews list */}
      {isLoading ? (
        <div className="space-y-2">{[...Array(5)].map((_, i) => <Skeleton key={i} className="h-16 rounded-lg" />)}</div>
      ) : reviews.length === 0 ? (
        <div className="border border-dashed border-border rounded-xl py-20 text-center space-y-3">
          <p className="text-sm font-medium text-foreground">No commit reviews yet</p>
          <p className="text-xs text-muted-foreground max-w-sm mx-auto">
            Connect a GitHub repo above. The platform will review every new commit on the watched branch automatically.
          </p>
          <Button size="sm" variant="outline" onClick={() => setShowConnectForm(true)}>
            <Plus size={13} /> Connect your first repo
          </Button>
        </div>
      ) : (
        <div className="rounded-xl border border-border overflow-hidden bg-card divide-y divide-border">
          {reviews.map(r => (
            <Link key={r.id} to={`/code-reviews/${r.id}`} className="flex items-center gap-4 px-5 py-4 hover:bg-muted/40 transition-colors group">
              <div className="shrink-0">{severityBadge(r.severity)}</div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <code className="text-xs font-mono text-muted-foreground">{r.commit_sha.slice(0, 7)}</code>
                  <span className="text-sm font-medium text-foreground truncate">{r.commit_message?.split('\n')[0] ?? 'No message'}</span>
                </div>
                <div className="flex items-center gap-3 mt-1 text-[11px] text-muted-foreground">
                  <span>{r.repo_full_name}</span>
                  <span className="flex items-center gap-1"><GitBranch size={10} />{r.branch}</span>
                  <span>by {r.author}</span>
                  <span className="text-emerald-600 dark:text-emerald-400">+{r.lines_added}</span>
                  <span className="text-red-500">-{r.lines_deleted}</span>
                  <span>{r.files_changed} file{r.files_changed !== 1 ? 's' : ''}</span>
                  {r.confidence != null && <span>{r.confidence}% confidence</span>}
                </div>
              </div>
              <div className="text-[11px] text-muted-foreground shrink-0">
                {formatDistanceToNow(new Date(r.reviewed_at), { addSuffix: true })}
              </div>
              <ChevronRight size={14} className="text-muted-foreground shrink-0 opacity-0 group-hover:opacity-100 transition-opacity" />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
