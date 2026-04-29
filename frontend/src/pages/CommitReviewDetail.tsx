import React from 'react';
import { useParams, Link } from 'react-router-dom';
import { toast } from '@/lib/toast';
import { useCommitReview, useReReview } from '../hooks/useApi';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { PageHeader } from '@/components/PageHeader';
import { cn } from '@/lib/utils';
import { formatDistanceToNow } from 'date-fns';
import { GitBranch, ExternalLink, RefreshCw, Shield, Zap, BarChart2, Code2, AlertTriangle } from 'lucide-react';
import type { ReviewFinding, ReviewSeverity } from '../types';

const CATEGORY_META: Record<string, { label: string; icon: React.ElementType; color: string }> = {
  security:         { label: 'Security Issues',           icon: Shield,        color: 'text-red-500' },
  unusual_patterns: { label: 'Unusual / Suspicious',      icon: AlertTriangle, color: 'text-orange-500' },
  performance:      { label: 'Performance Issues',         icon: Zap,           color: 'text-amber-500' },
  code_quality:     { label: 'Code Quality',               icon: Code2,         color: 'text-blue-500' },
};

function severityBadge(s: ReviewSeverity) {
  if (s === 'CRITICAL') return <Badge variant="destructive">Critical</Badge>;
  if (s === 'WARNING')  return <Badge variant="destructive" className="bg-orange-500/10 text-orange-500 border-orange-500/20">Warning</Badge>;
  if (s === 'INFO')     return <Badge variant="secondary">Info</Badge>;
  return <Badge variant="outline" className="border-emerald-500/30 text-emerald-600 dark:text-emerald-400">Clean</Badge>;
}

function FindingCard({ finding }: { finding: ReviewFinding }) {
  const meta = CATEGORY_META[finding.category] ?? { label: finding.category, icon: BarChart2, color: 'text-muted-foreground' };
  const Icon = meta.icon;
  const isCritical = finding.severity === 'CRITICAL';

  return (
    <div className={cn(
      'rounded-lg border p-4 space-y-2',
      isCritical ? 'border-red-500/30 bg-red-500/5' : 'border-border bg-muted/20'
    )}>
      <div className="flex items-start gap-2">
        {severityBadge(finding.severity)}
        <span className="text-sm font-medium text-foreground">{finding.title}</span>
        {finding.file_path && (
          <code className="ml-auto text-[10px] font-mono text-muted-foreground bg-muted px-1.5 py-0.5 rounded shrink-0">
            {finding.file_path}
          </code>
        )}
      </div>
      <p className="text-xs text-muted-foreground leading-relaxed">{finding.description}</p>
      <div className="flex items-start gap-1.5 pt-1">
        <span className="text-[10px] font-medium text-primary shrink-0 mt-0.5">▶ Fix:</span>
        <p className="text-xs text-foreground">{finding.recommendation}</p>
      </div>
    </div>
  );
}

function FindingsSection({ category, findings }: { category: string; findings: ReviewFinding[] }) {
  const meta = CATEGORY_META[category] ?? { label: category, icon: BarChart2, color: 'text-muted-foreground' };
  const Icon = meta.icon;
  return (
    <div className="space-y-3">
      <div className={cn('flex items-center gap-2 text-sm font-semibold', meta.color)}>
        <Icon size={15} />
        {meta.label}
      </div>
      {findings.map((f, i) => <FindingCard key={i} finding={f} />)}
    </div>
  );
}

export default function CommitReviewDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: review, isLoading } = useCommitReview(id ?? null);
  const reReview = useReReview();

  if (isLoading) return (
    <div className="space-y-6">
      <Skeleton className="h-10 w-64" />
      <Skeleton className="h-32 rounded-xl" />
      <Skeleton className="h-48 rounded-xl" />
    </div>
  );

  if (!review) return (
    <div className="text-center py-20 text-muted-foreground">Review not found.</div>
  );

  // Group findings by category
  const byCategory: Record<string, ReviewFinding[]> = {};
  for (const f of review.findings ?? []) {
    if (!byCategory[f.category]) byCategory[f.category] = [];
    byCategory[f.category].push(f);
  }
  const categoryOrder = ['security', 'unusual_patterns', 'performance', 'code_quality'];

  return (
    <div className="space-y-6 max-w-4xl">
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/' },
          { label: 'Code Reviews', href: '/code-reviews' },
          { label: review.commit_sha.slice(0, 7) },
        ]}
        title={review.commit_message?.split('\n')[0] ?? review.commit_sha.slice(0, 7)}
        description={`by ${review.author} · ${formatDistanceToNow(new Date(review.reviewed_at), { addSuffix: true })}`}
        actions={
          <div className="flex gap-2">
            {review.commit_url && (
              <a href={review.commit_url} target="_blank" rel="noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-border text-sm font-medium text-foreground hover:bg-muted transition-colors">
                <ExternalLink size={13} /> Open on GitHub
              </a>
            )}
            <Button size="sm" variant="outline" loading={reReview.isPending}
              onClick={async () => {
                try {
                  await reReview.mutateAsync(review.id);
                  toast.success('Re-review queued');
                } catch { toast.error('Re-review failed'); }
              }}>
              <RefreshCw size={13} /> Re-review
            </Button>
          </div>
        }
      />

      {/* Header card */}
      <Card>
        <CardContent className="pt-5">
          <div className="flex items-center gap-4 flex-wrap">
            {severityBadge(review.severity)}
            <code className="text-xs font-mono text-muted-foreground">{review.commit_sha.slice(0, 8)}</code>
            <div className="flex items-center gap-1 text-xs text-muted-foreground">
              <GitBranch size={11} />{review.repo_full_name} / {review.branch}
            </div>
          </div>

          {/* Stats row */}
          <div className="grid grid-cols-4 gap-4 mt-5">
            {[
              { label: 'Files changed', value: review.files_changed },
              { label: 'Lines added',   value: `+${review.lines_added}`,   cls: 'text-emerald-500' },
              { label: 'Lines deleted', value: `-${review.lines_deleted}`, cls: 'text-red-500' },
              { label: 'Confidence',    value: review.confidence != null ? `${review.confidence}%` : '—' },
            ].map(({ label, value, cls }) => (
              <div key={label} className="text-center">
                <p className={cn('text-2xl font-bold', cls ?? 'text-foreground')}>{value}</p>
                <p className="text-[11px] text-muted-foreground mt-0.5">{label}</p>
              </div>
            ))}
          </div>

          {/* Summary */}
          {review.summary && (
            <p className="text-sm text-muted-foreground mt-5 leading-relaxed border-t border-border pt-4">
              {review.summary}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Findings */}
      {(review.findings?.length ?? 0) === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <p className="text-sm font-medium text-emerald-600 dark:text-emerald-400">No issues found</p>
            <p className="text-xs text-muted-foreground mt-1">This commit looks clean.</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-6">
          {categoryOrder
            .filter(cat => byCategory[cat]?.length)
            .map(cat => (
              <FindingsSection key={cat} category={cat} findings={byCategory[cat]} />
            ))}
        </div>
      )}

      {/* Changed files */}
    </div>
  );
}
