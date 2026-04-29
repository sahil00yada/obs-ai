import React, { useState } from 'react';
import { toast } from '@/lib/toast';
import {
  useConfigureLLM, useOrgToken, useRotateOrgToken, useRevealOrgToken, useUpdateVertical,
} from '../hooks/useApi';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/PageHeader';
import { useAuth } from '../hooks/useAuth';
import { Badge } from '@/components/ui/badge';
import { Eye, EyeOff, Copy, RefreshCw } from 'lucide-react';
import { useVertical } from '../hooks/useVertical';

const COMMON_TIMEZONES = [
  'UTC',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'America/Sao_Paulo',
  'Europe/London',
  'Europe/Paris',
  'Europe/Berlin',
  'Europe/Moscow',
  'Asia/Kolkata',
  'Asia/Shanghai',
  'Asia/Tokyo',
  'Asia/Singapore',
  'Australia/Sydney',
  'Pacific/Auckland',
];

const selectCls = "flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring text-foreground";

export default function SettingsPage() {
  const { user } = useAuth();
  const { activeVertical } = useVertical();
  const configureLLM = useConfigureLLM();
  const { data: orgToken } = useOrgToken();
  const rotateToken = useRotateOrgToken();
  const updateVertical = useUpdateVertical(activeVertical?.id ?? '');
  const [selectedTz, setSelectedTz] = useState(activeVertical?.timezone ?? 'UTC');
  const revealToken = useRevealOrgToken();

  const [llmProvider, setLlmProvider] = useState('claude');
  const [llmKey, setLlmKey] = useState('');
  const [slackWebhook, setSlackWebhook] = useState('');
  const [revealedToken, setRevealedToken] = useState<string | null>(null);
  const [revealedYaml, setRevealedYaml] = useState<string | null>(null);
  const [showYaml, setShowYaml] = useState(false);
  const [confirmRotate, setConfirmRotate] = useState(false);

  async function handleLLM(e: React.FormEvent) {
    e.preventDefault();
    try {
      await configureLLM.mutateAsync({ llm_provider: llmProvider, api_key: llmKey });
      setLlmKey('');
      toast.success('LLM key saved', { description: 'API key encrypted and stored.' });
    } catch {
      toast.error('Failed to save LLM key');
    }
  }

  async function handleSlack(e: React.FormEvent) {
    e.preventDefault();
    try {
      const token = localStorage.getItem('obs_token');
      const res = await fetch('/v1/org/slack-webhook', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ webhook_url: slackWebhook }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSlackWebhook('');
      toast.success('Slack webhook saved');
    } catch {
      toast.error('Failed to save Slack webhook');
    }
  }

  async function handleReveal() {
    try {
      const data = await revealToken.mutateAsync();
      setRevealedToken(data.token);
      setRevealedYaml(data.otel_config_yaml);
    } catch (e: any) {
      if (e.message?.includes('created before')) {
        toast.warning('Rotate token first', {
          description: 'Your token predates encrypted storage. Rotate it once to enable reveal.',
        });
      } else {
        toast.error('Failed to reveal token');
      }
    }
  }

  async function handleRotate() {
    try {
      const data = await rotateToken.mutateAsync();
      setRevealedToken(data.token);
      setRevealedYaml(data.otel_config_yaml);
      setConfirmRotate(false);
      toast.success('Token rotated', { description: 'Update your OTel Collector config with the new token.' });
    } catch {
      toast.error('Failed to rotate token');
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: 'Dashboard', href: '/' }, { label: 'Settings' }]}
        title="Settings"
        description="Organization and integration configuration"
      />

      {/* Org info */}
      <Card>
        <CardHeader><CardTitle>Organization</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          <Row label="Email" value={user?.email ?? '—'} />
          <Row label="Role" value={
            <Badge variant={user?.is_super_admin ? 'destructive' : 'secondary'}>
              {user?.is_super_admin ? 'Super Admin' : user?.role}
            </Badge>
          } />
          <Row label="Org ID" value={
            <code className="text-xs font-mono text-muted-foreground bg-muted rounded px-2 py-0.5">
              {user?.org_id}
            </code>
          } />
        </CardContent>
      </Card>

      {/* Vertical timezone */}
      {activeVertical && (
        <Card>
          <CardHeader><CardTitle>Vertical Settings</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <p className="text-xs text-muted-foreground">
              Timezone for <strong className="text-foreground">{activeVertical.name}</strong>.
              All timestamps across incidents, logs, and metrics will display in this timezone.
            </p>
            <div className="flex items-end gap-3">
              <div className="space-y-1.5 flex-1">
                <label className="text-xs font-medium text-muted-foreground">Timezone</label>
                <select
                  aria-label="Vertical timezone"
                  value={selectedTz}
                  onChange={e => setSelectedTz(e.target.value)}
                  className={selectCls}
                >
                  {COMMON_TIMEZONES.map(tz => (
                    <option key={tz} value={tz}>{tz.replace(/_/g, ' ')}</option>
                  ))}
                </select>
              </div>
              <Button
                size="sm"
                loading={updateVertical.isPending}
                disabled={selectedTz === activeVertical.timezone}
                onClick={async () => {
                  try {
                    await updateVertical.mutateAsync({ timezone: selectedTz });
                    toast.success('Timezone updated', { description: `All timestamps now shown in ${selectedTz}.` });
                  } catch {
                    toast.error('Failed to update timezone');
                  }
                }}
              >
                Save
              </Button>
            </div>
            <p className="text-[10px] text-muted-foreground">
              Current: <span className="font-mono">{activeVertical.timezone}</span>
            </p>
          </CardContent>
        </Card>
      )}

      {/* Org Token */}
      <Card>
        <CardHeader>
          <CardTitle>OTel Collector Token</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-xs text-muted-foreground">
            One token per org. Use it in your OTel Collector config to send data to ObsAI.
            Services auto-register from <code className="bg-muted px-1 rounded">service.namespace</code>.
          </p>

          {orgToken ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <span className="text-xs text-muted-foreground">Token hint:</span>
                  <code className="text-xs font-mono bg-muted px-2 py-0.5 rounded">
                    ••••{orgToken.token_hint}
                  </code>
                  {orgToken.revoked && (
                    <Badge variant="destructive" className="text-[10px]">Revoked</Badge>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {!revealedToken && !orgToken.revoked && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={handleReveal}
                      loading={revealToken.isPending}
                    >
                      <Eye size={12} className="mr-1" />
                      Reveal
                    </Button>
                  )}
                  {confirmRotate ? (
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-muted-foreground">Rotate? Old token stops working.</span>
                      <button
                        type="button"
                        onClick={handleRotate}
                        disabled={rotateToken.isPending}
                        className="text-xs font-medium text-destructive hover:underline disabled:opacity-50"
                      >
                        {rotateToken.isPending ? 'Rotating…' : 'Yes, rotate'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmRotate(false)}
                        className="text-xs text-muted-foreground hover:text-foreground"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <Button size="sm" variant="outline" onClick={() => setConfirmRotate(true)}>
                      <RefreshCw size={12} className="mr-1" />
                      Rotate
                    </Button>
                  )}
                </div>
              </div>

              {revealedToken && (
                <div className="space-y-2 border border-border rounded-lg p-3 bg-muted/30">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium">Full token</span>
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard.writeText(revealedToken);
                        toast.success('Token copied');
                      }}
                      className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                    >
                      <Copy size={11} />
                      Copy
                    </button>
                  </div>
                  <code className="block text-xs font-mono break-all text-foreground bg-muted rounded px-2 py-1.5">
                    {revealedToken}
                  </code>

                  <button
                    type="button"
                    onClick={() => setShowYaml(v => !v)}
                    className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground mt-1"
                  >
                    {showYaml ? <EyeOff size={11} /> : <Eye size={11} />}
                    {showYaml ? 'Hide' : 'Show'} OTel Collector config
                  </button>

                  {showYaml && revealedYaml && (
                    <div className="relative mt-1">
                      <button
                        type="button"
                        onClick={() => {
                          navigator.clipboard.writeText(revealedYaml);
                          toast.success('Config copied');
                        }}
                        className="absolute top-2 right-2 flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground bg-muted/80 rounded px-1.5 py-0.5"
                      >
                        <Copy size={10} />
                        Copy
                      </button>
                      <pre className="text-[10px] font-mono bg-muted rounded p-3 overflow-x-auto whitespace-pre leading-relaxed max-h-64 overflow-y-auto">
                        {revealedYaml}
                      </pre>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="text-xs text-muted-foreground py-2">
              No token found. This should not happen — contact support or rotate to generate a new one.
              <Button size="sm" variant="outline" className="mt-2 block" onClick={handleRotate}>
                <RefreshCw size={12} className="mr-1" />
                Generate token
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* LLM config */}
      <Card>
        <CardHeader><CardTitle>LLM Provider</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <p className="text-xs text-muted-foreground">
            Used for AI root-cause analysis. Keys are encrypted with AES-256-GCM before storage.
          </p>
          <form onSubmit={handleLLM} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Provider</label>
                <select aria-label="LLM Provider" value={llmProvider}
                  onChange={e => setLlmProvider(e.target.value)} className={selectCls}>
                  <option value="claude">Anthropic (Claude)</option>
                  <option value="openai">OpenAI (GPT-4o)</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">New API key</label>
                <Input type="password" required value={llmKey}
                  onChange={e => setLlmKey(e.target.value)} placeholder="sk-ant-…" />
              </div>
            </div>
            <Button type="submit" size="sm" loading={configureLLM.isPending}>Update Key</Button>
          </form>
        </CardContent>
      </Card>

      {/* Slack */}
      <Card>
        <CardHeader><CardTitle>Slack Alerts</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <p className="text-xs text-muted-foreground">
            Incoming webhook URL for incident notifications.
          </p>
          <form onSubmit={handleSlack} className="flex gap-2">
            <Input required type="url" value={slackWebhook}
              onChange={e => setSlackWebhook(e.target.value)}
              placeholder="https://hooks.slack.com/services/…"
              className="flex-1" />
            <Button type="submit" size="sm">Save</Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between text-sm py-0.5">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-foreground font-medium">{value}</span>
    </div>
  );
}
