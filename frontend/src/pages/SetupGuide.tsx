import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useVertical } from '@/hooks/useVertical';
import { useOrgToken, useRevealOrgToken } from '@/hooks/useApi';
import { toast } from '@/lib/toast';
import { cn } from '@/lib/utils';
import {
  CheckCircle2, Circle, Copy, ChevronDown, ChevronUp,
  Layers, Key, Code2, Server, Radio, ArrowRight, Database, Cloud,
} from 'lucide-react';

// ── Code block with copy ──────────────────────────────────────────────────────

function CodeBlock({ code, language = 'bash' }: { code: string; language?: string }) {
  const [copied, setCopied] = useState(false);
  function copy() {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }
  return (
    <div className="relative group rounded-lg border border-border bg-[#0d1117] overflow-hidden">
      <div className="flex items-center justify-between px-4 py-2 border-b border-border/60">
        <span className="text-[10px] font-mono text-muted-foreground uppercase tracking-wider">{language}</span>
        <button
          onClick={copy}
          className="flex items-center gap-1 text-[10px] text-muted-foreground hover:text-foreground transition-colors"
        >
          <Copy size={10} />
          {copied ? 'Copied!' : 'Copy'}
        </button>
      </div>
      <pre className="p-4 text-xs font-mono text-[#e6edf3] overflow-x-auto leading-relaxed whitespace-pre">
        {code}
      </pre>
    </div>
  );
}

// ── Collapsible step ──────────────────────────────────────────────────────────

function Step({
  number, icon: Icon, title, subtitle, done, open, onToggle, children,
}: {
  number: number;
  icon: any;
  title: string;
  subtitle: string;
  done?: boolean;
  open: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}) {

  return (
    <div className={cn(
      'rounded-xl border transition-colors',
      open ? 'border-primary/40 bg-card' : 'border-border bg-card/50',
    )}>
      <button
        type="button"
        onClick={onToggle}
        className="w-full flex items-center gap-4 p-5 text-left"
      >
        <div className={cn(
          'size-9 rounded-full flex items-center justify-center shrink-0 text-sm font-bold transition-colors',
          done
            ? 'bg-emerald-500/15 text-emerald-400'
            : open
              ? 'bg-primary/15 text-primary'
              : 'bg-muted text-muted-foreground',
        )}>
          {done ? <CheckCircle2 size={18} /> : <span>{number}</span>}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            <Icon size={14} className={open ? 'text-primary' : 'text-muted-foreground'} />
            <p className={cn('text-sm font-semibold', open ? 'text-foreground' : 'text-muted-foreground')}>
              {title}
            </p>
          </div>
          <p className="text-xs text-muted-foreground mt-0.5">{subtitle}</p>
        </div>
        {open ? <ChevronUp size={14} className="text-muted-foreground shrink-0" /> : <ChevronDown size={14} className="text-muted-foreground shrink-0" />}
      </button>

      {open && (
        <div className="px-5 pb-5 space-y-4 border-t border-border/50 pt-4">
          {children}
        </div>
      )}
    </div>
  );
}

// ── Token reveal helper ───────────────────────────────────────────────────────

function TokenReveal() {
  const { data: orgToken } = useOrgToken();
  const reveal = useRevealOrgToken();
  const [token, setToken] = useState<string | null>(null);

  async function handleReveal() {
    try {
      const data = await reveal.mutateAsync();
      setToken(data.token);
    } catch {
      toast.error('Could not reveal token — try rotating it in Settings first.');
    }
  }

  if (token) {
    return (
      <div className="space-y-2">
        <p className="text-xs text-muted-foreground">Your org token (keep this secret):</p>
        <div className="flex items-center gap-2">
          <code className="flex-1 text-xs font-mono bg-muted rounded px-3 py-2 break-all text-foreground">{token}</code>
          <button
            onClick={() => { navigator.clipboard.writeText(token); toast.success('Token copied'); }}
            className="shrink-0 p-2 text-muted-foreground hover:text-foreground"
          >
            <Copy size={13} />
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-3 p-3 rounded-lg bg-muted/40 border border-border text-sm">
      <span className="text-muted-foreground text-xs">
        Token hint: <code className="font-mono">••••{orgToken?.token_hint ?? '????'}</code>
      </span>
      <button
        onClick={handleReveal}
        disabled={reveal.isPending}
        className="ml-auto text-xs text-primary hover:underline disabled:opacity-50"
      >
        {reveal.isPending ? 'Revealing…' : 'Reveal full token'}
      </button>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function SetupGuidePage() {
  const { activeVertical, verticals } = useVertical();
  const vertical = activeVertical ?? verticals[0];
  const vName = vertical?.name ?? 'Payments';
  const [openStep, setOpenStep] = useState(1);
  function toggleStep(n: number) { setOpenStep(s => (s === n ? 0 : n)); }

  const collectorYaml = `receivers:
  otlp:
    protocols:
      grpc:
        endpoint: 0.0.0.0:4317
      http:
        endpoint: 0.0.0.0:4318

processors:
  batch:
    timeout: 5s

exporters:
  otlp_http:
    # host.docker.internal resolves to your Mac from inside Docker
    # Use localhost only if running the collector outside Docker
    traces_endpoint: http://host.docker.internal:8000/ingest
    metrics_endpoint: http://host.docker.internal:8000/ingest
    logs_endpoint: http://host.docker.internal:8000/ingest
    encoding: json
    headers:
      Authorization: "Bearer YOUR_ORG_TOKEN"

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlp_http]
    metrics:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlp_http]
    logs:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlp_http]`;

  // Python
  const pythonInit = `# tracing.py  ← create this file in your project root
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource

def init_tracing():
    resource = Resource.create({
        "service.name": "my-service",       # unique name for this service
        "service.namespace": "${vName}",    # must match your vertical exactly
        "service.sensitivity": "MEDIUM",    # LOW | MEDIUM | HIGH
    })
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint="http://localhost:4318/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)`;

  const pythonMain = `# main.py (or app.py) — call init_tracing() before anything else
from tracing import init_tracing
init_tracing()

# your existing app code below...
from flask import Flask
app = Flask(__name__)

tracer = trace.get_tracer(__name__)

@app.route("/")
def index():
    with tracer.start_as_current_span("handle-request"):
        return "Hello!"`;

  const pythonRun = `# Run exactly as you normally would — no special flags needed
python main.py
# or
uvicorn main:app --reload`;

  // Node — recommended: zero-code auto-instrumentation via env vars
  const nodeInstall = `npm install @opentelemetry/auto-instrumentations-node
npm install --save-dev dotenv-cli`;

  const nodeEnv = `# Add these to your .env file
OTEL_SERVICE_NAME=my-service
OTEL_RESOURCE_ATTRIBUTES=service.namespace=${vName},service.sensitivity=MEDIUM
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
OTEL_EXPORTER_OTLP_PROTOCOL=http/json`;

  const nodePackageJson = `// package.json — update your start/dev scripts
// dotenv-cli loads .env BEFORE the process starts (required for OTel to see the vars)
// --import loads tracing BEFORE your app code (works for both CJS and ESM)
{
  "scripts": {
    "start": "dotenv -e .env -- node --import @opentelemetry/auto-instrumentations-node/register src/index.js",
    "dev":   "dotenv -e .env -- nodemon --exec \\"node --import @opentelemetry/auto-instrumentations-node/register\\" src/index.js"
  }
}`;

  const nodeRun = `# Replace src/index.js with your actual entry file
npm run dev`;

  const nodeInit = `# No tracing file needed — zero-code instrumentation via env vars
# OTel reads OTEL_* vars and auto-instruments Express, MongoDB, fetch, etc.
# The dotenv-cli prefix ensures vars are loaded before OTel initializes.`;

  const nodePackageJsonNote = `# Check your package.json "main" or "scripts.dev" to find your entry file.
# Common entry files: src/index.js, index.js, server.js, app.js
# Replace "src/index.js" in the scripts above with your actual entry file.`;

  // Go
  const goSdk = `// tracing.go  ← create this file in your package
package main

import (
    "go.opentelemetry.io/otel"
    "go.opentelemetry.io/otel/attribute"
    "go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
    "go.opentelemetry.io/otel/sdk/resource"
    sdktrace "go.opentelemetry.io/otel/sdk/trace"
    semconv "go.opentelemetry.io/otel/semconv/v1.21.0"
)

func initTracing(ctx context.Context) func() {
    exporter, _ := otlptracehttp.New(ctx,
        otlptracehttp.WithEndpoint("localhost:4318"),
        otlptracehttp.WithInsecure(),
    )
    res, _ := resource.New(ctx,
        resource.WithAttributes(
            semconv.ServiceNameKey.String("my-service"),
            semconv.ServiceNamespaceKey.String("${vName}"),
            attribute.String("service.sensitivity", "MEDIUM"),
        ),
    )
    tp := sdktrace.NewTracerProvider(
        sdktrace.WithBatcher(exporter),
        sdktrace.WithResource(res),
    )
    otel.SetTracerProvider(tp)
    return func() { tp.Shutdown(ctx) }
}`;

  const dockerCompose = `version: '3.8'
services:
  otel-collector:
    image: otel/opentelemetry-collector-contrib:latest
    volumes:
      - ./otel-collector.yaml:/etc/otelcol-contrib/config.yaml  # filename must match exactly
    ports:
      - "4317:4317"   # gRPC
      - "4318:4318"   # HTTP
    restart: unless-stopped`;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-xl font-semibold">Setup Guide</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Follow these steps to start sending telemetry data to ObsAI. Services auto-register from your OTel data — no manual configuration needed.
        </p>
      </div>

      {/* Progress overview */}
      <div className="grid grid-cols-5 gap-2">
        {[
          { label: 'Vertical', icon: Layers },
          { label: 'Token', icon: Key },
          { label: 'Collector', icon: Server },
          { label: 'SDK', icon: Code2 },
          { label: 'Live data', icon: Radio },
        ].map(({ label, icon: Icon }, i) => (
          <div key={label} className="flex flex-col items-center gap-1.5">
            <div className={cn(
              'size-9 rounded-full border-2 flex items-center justify-center',
              i + 1 < openStep ? 'border-emerald-500 bg-emerald-500/10 text-emerald-400' : i + 1 === openStep ? 'border-primary bg-primary/10 text-primary' : 'border-border text-muted-foreground',
            )}>
              <Icon size={14} />
            </div>
            <span className="text-[10px] text-muted-foreground">{label}</span>
            {i < 4 && <ArrowRight size={10} className="text-border absolute" style={{ display: 'none' }} />}
          </div>
        ))}
      </div>

      {/* Steps */}
      <div className="space-y-3">

        {/* Step 1 */}
        <Step number={1} icon={Layers} title="Create a vertical" subtitle="A vertical groups services by domain (e.g. Payments, Auth, Realtime)" done={!!vertical} open={openStep === 1} onToggle={() => toggleStep(1)}>
          <p className="text-sm text-muted-foreground">
            Verticals are the top-level namespaces in ObsAI. Every service must belong to one.
            The vertical name <strong className="text-foreground">must exactly match</strong> the{' '}
            <code className="bg-muted px-1 rounded text-xs">service.namespace</code> attribute in your OTel SDK (case-sensitive).
          </p>
          {vertical ? (
            <div className="flex items-center gap-2 p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-sm">
              <CheckCircle2 size={14} className="text-emerald-400 shrink-0" />
              <span>
                Vertical <strong className="text-foreground">"{vertical.name}"</strong> is ready.
                Use <code className="bg-muted px-1 rounded text-xs">service.namespace="{vertical.name}"</code> in your SDK.
              </span>
            </div>
          ) : (
            <Link
              to="/onboarding"
              className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline font-medium"
            >
              Create your first vertical <ArrowRight size={13} />
            </Link>
          )}
        </Step>

        {/* Step 2 */}
        <Step number={2} icon={Key} title="Get your org token" subtitle="One token per org — used by the OTel Collector to authenticate" open={openStep === 2} onToggle={() => toggleStep(2)}>
          <p className="text-sm text-muted-foreground">
            Your org token authenticates the OTel Collector. It's auto-generated at signup and never shown in logs.
            You can rotate it anytime from Settings.
          </p>
          <TokenReveal />
          <p className="text-xs text-muted-foreground">
            Need to manage your token?{' '}
            <Link to="/settings" className="text-primary hover:underline">Go to Settings →</Link>
          </p>
        </Step>

        {/* Step 3 */}
        <Step number={3} icon={Server} title="Run the OTel Collector" subtitle="Receives telemetry from your services and forwards to ObsAI" open={openStep === 3} onToggle={() => toggleStep(3)}>
          <p className="text-sm text-muted-foreground">
            The OpenTelemetry Collector acts as a proxy between your services and ObsAI.
            Replace <code className="bg-muted px-1 rounded text-xs">YOUR_ORG_TOKEN</code> with the token from step 2.
          </p>

          <div className="space-y-3">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">1. Save as <code className="normal-case font-mono bg-muted px-1 rounded">otel-collector.yaml</code> in your project root</p>
            <CodeBlock code={collectorYaml} language="yaml" />

            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">2. Run with Docker Compose (recommended)</p>
            <CodeBlock code={dockerCompose} language="yaml" />

            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Or run directly with Docker</p>
            <CodeBlock
              code={`docker run --rm \\
  -v $(pwd)/otel-collector.yaml:/etc/otelcol-contrib/config.yaml \\
  -p 4317:4317 -p 4318:4318 \\
  otel/opentelemetry-collector-contrib:latest`}
              language="bash"
            />

            <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-700 dark:text-amber-400 space-y-1">
              <p className="font-semibold">Important notes</p>
              <ul className="space-y-1 text-amber-700/80 dark:text-amber-300/80 list-disc list-inside">
                <li>The filename in <code className="font-mono">-v</code> must exactly match: <code className="font-mono">otel-collector.yaml</code></li>
                <li><code className="font-mono">host.docker.internal</code> lets Docker reach your Mac — don't change it to <code className="font-mono">localhost</code></li>
                <li>Start the collector before your service — not after</li>
              </ul>
            </div>
          </div>
        </Step>

        {/* Step 4 */}
        <Step number={4} icon={Code2} title="Instrument your service" subtitle="Add 3 resource attributes to your OTel SDK setup" open={openStep === 4} onToggle={() => toggleStep(4)}>
          <p className="text-sm text-muted-foreground">
            Add these three resource attributes to your SDK. ObsAI uses them to route telemetry to the right vertical and request approval for new services.
          </p>

          <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-700 dark:text-amber-400 space-y-1">
            <p className="font-semibold">Required attributes</p>
            <ul className="space-y-0.5 text-amber-700/80 dark:text-amber-300/80">
              <li><code className="font-mono">service.name</code> — unique name for this service</li>
              <li><code className="font-mono">service.namespace</code> — must match vertical name <strong>exactly</strong> ("{vName}")</li>
              <li><code className="font-mono">service.sensitivity</code> — <code>LOW</code>, <code>MEDIUM</code>, or <code>HIGH</code></li>
            </ul>
          </div>

          {/* Language tabs */}
          {(() => {
            const [lang, setLang] = useState<'python' | 'node' | 'go'>('python');
            return (
              <div className="space-y-2">
                <div className="flex gap-1">
                  {(['python', 'node', 'go'] as const).map(l => (
                    <button
                      key={l}
                      onClick={() => setLang(l)}
                      className={cn(
                        'px-3 py-1 text-xs rounded-md font-medium transition-colors',
                        lang === l ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground hover:text-foreground',
                      )}
                    >
                      {l === 'node' ? 'Node.js' : l.charAt(0).toUpperCase() + l.slice(1)}
                    </button>
                  ))}
                </div>
                {lang === 'python' && (
                  <div className="space-y-4">
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Install dependencies</p>
                      <CodeBlock code="pip install opentelemetry-sdk opentelemetry-exporter-otlp-proto-http" language="bash" />
                    </div>
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">1. Create <code className="normal-case font-mono bg-muted px-1 rounded">tracing.py</code> in your project root</p>
                      <CodeBlock code={pythonInit} language="python" />
                    </div>
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">2. Call it at the top of your entry point</p>
                      <CodeBlock code={pythonMain} language="python" />
                    </div>
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">3. Run your app as normal</p>
                      <CodeBlock code={pythonRun} language="bash" />
                    </div>
                  </div>
                )}
                {lang === 'node' && (
                  <div className="space-y-4">
                    <div className="rounded-lg border border-blue-500/20 bg-blue-500/5 p-3 text-xs text-blue-400 space-y-1">
                      <p className="font-semibold">Zero-code approach — works with both CJS and ESM</p>
                      <p className="text-blue-300/80">
                        No tracing file needed. OTel reads env vars and auto-instruments Express, MongoDB, fetch, etc.
                        We use <code className="font-mono">dotenv-cli</code> so vars load before OTel initializes — not after.
                      </p>
                    </div>

                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">1. Install</p>
                      <CodeBlock code={nodeInstall} language="bash" />
                    </div>

                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">2. Add to your <code className="normal-case font-mono bg-muted px-1 rounded">.env</code> file</p>
                      <CodeBlock code={nodeEnv} language="bash" />
                    </div>

                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">3. Update <code className="normal-case font-mono bg-muted px-1 rounded">package.json</code> scripts</p>
                      <CodeBlock code={nodePackageJson} language="json" />
                      <p className="text-xs text-muted-foreground">
                        Replace <code className="font-mono bg-muted px-1 rounded">src/index.js</code> with your actual entry file.
                        Check your <code className="font-mono bg-muted px-1 rounded">"main"</code> field or existing dev script to find it.
                      </p>
                    </div>

                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">4. Run as normal</p>
                      <CodeBlock code={nodeRun} language="bash" />
                    </div>

                    <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-700 dark:text-amber-400 space-y-1">
                      <p className="font-semibold">Common pitfalls</p>
                      <ul className="space-y-1 text-amber-700/80 dark:text-amber-300/80 list-disc list-inside">
                        <li>Don't use plain <code className="font-mono">nodemon</code> or <code className="font-mono">node</code> without the dotenv prefix — OTel won't see your vars</li>
                        <li><code className="font-mono">service.namespace</code> must match your vertical name exactly (case-sensitive: "{vName}")</li>
                        <li>Don't use <code className="font-mono">--require</code> with ESM projects (<code className="font-mono">"type":"module"</code> in package.json) — use <code className="font-mono">--import</code></li>
                        <li>The OTel Collector must be running before you start your service</li>
                      </ul>
                    </div>
                  </div>
                )}
                {lang === 'go' && (
                  <div className="space-y-4">
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Install dependencies</p>
                      <CodeBlock code="go get go.opentelemetry.io/otel go.opentelemetry.io/otel/sdk go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp" language="bash" />
                    </div>
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">1. Create <code className="normal-case font-mono bg-muted px-1 rounded">tracing.go</code> in your package</p>
                      <CodeBlock code={goSdk} language="go" />
                    </div>
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">2. Call it from main.go</p>
                      <CodeBlock code={`func main() {\n    ctx := context.Background()\n    shutdown := initTracing(ctx)\n    defer shutdown()\n\n    // your existing app code below...\n}`} language="go" />
                    </div>
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">3. Run your app as normal</p>
                      <CodeBlock code="go run ." language="bash" />
                    </div>
                  </div>
                )}
              </div>
            );
          })()}
        </Step>

        {/* Step 5 */}
        <Step number={5} icon={Radio} title="Watch data arrive" subtitle="Services auto-register — approve them in the Services tab" open={openStep === 5} onToggle={() => toggleStep(5)}>
          <p className="text-sm text-muted-foreground">
            Once your service sends data, ObsAI creates a <strong className="text-foreground">Service Request</strong> for admin approval.
            During the approval window, all events are buffered and replayed once approved.
          </p>

          <div className="grid grid-cols-3 gap-3 text-xs">
            {[
              { step: '1', label: 'Data arrives', desc: 'OTel Collector forwards to ObsAI ingest endpoint' },
              { step: '2', label: 'Request created', desc: 'Bell notification fires. Service Requests tab shows pending approval.' },
              { step: '3', label: 'Approve & replay', desc: 'Admin approves → service registers, buffered events replayed.' },
            ].map(({ step, label, desc }) => (
              <div key={step} className="rounded-lg border border-border bg-muted/20 p-3 space-y-1">
                <div className="size-5 rounded-full bg-primary/15 text-primary text-[10px] font-bold flex items-center justify-center">{step}</div>
                <p className="font-medium text-foreground">{label}</p>
                <p className="text-muted-foreground leading-relaxed">{desc}</p>
              </div>
            ))}
          </div>

          <div className="flex items-center gap-3 pt-1">
            <Link
              to="/services"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
            >
              Go to Services <ArrowRight size={13} />
            </Link>
            <span className="text-muted-foreground text-xs">to see pending requests</span>
          </div>
        </Step>

      </div>

      {/* Advanced sources */}
      <AdvancedSources vName={vName} />

      {/* Help callout */}
      <div className="rounded-xl border border-border bg-muted/20 p-5 text-sm text-muted-foreground">
        <p className="font-medium text-foreground mb-1">Having trouble?</p>
        <ul className="space-y-1 text-xs list-disc list-inside">
          <li>Ensure <code className="bg-muted px-1 rounded">service.namespace</code> matches your vertical name <strong>exactly</strong> (case-sensitive)</li>
          <li>Verify the collector can reach <code className="bg-muted px-1 rounded">http://localhost:8000</code></li>
          <li>Check the Notifications bell — namespace mismatches and missing fields generate alerts</li>
          <li>Pending requests expire after 24h — data is buffered until then</li>
        </ul>
      </div>
    </div>
  );
}

// ── Advanced sources section ──────────────────────────────────────────────────

function AdvancedSources({ vName }: { vName: string }) {
  const [tab, setTab] = useState<'postgres' | 'rds' | 'codepipeline'>('postgres');

  const resourceProcessor = `processors:
  resource:
    attributes:
      - key: service.namespace
        value: "${vName}"        # must match your vertical name exactly
        action: upsert
      - key: service.name
        value: "postgres"        # change per source
        action: upsert
      - key: service.sensitivity
        value: "HIGH"
        action: upsert`;

  const postgresReceiver = `receivers:
  otlp:                          # keep your existing OTLP receiver
    protocols:
      grpc: { endpoint: 0.0.0.0:4317 }
      http: { endpoint: 0.0.0.0:4318 }

  postgresql:
    endpoint: host.docker.internal:5432   # or your DB host
    username: YOUR_DB_USER
    password: YOUR_DB_PASSWORD
    databases: [your_db_name]
    collection_interval: 30s
    tls:
      insecure: true             # set to false + add certs for prod

service:
  pipelines:
    metrics:
      receivers: [otlp, postgresql]   # add postgresql here
      processors: [resource, batch]
      exporters: [otlp_http]
    traces:
      receivers: [otlp]
      processors: [resource, batch]
      exporters: [otlp_http]
    logs:
      receivers: [otlp]
      processors: [resource, batch]
      exporters: [otlp_http]`;

  const rdsReceiver = `receivers:
  awscloudwatch:
    region: ap-south-1           # your AWS region
    metrics:
      poll_interval: 1m
      named:
        AWS/RDS:
          - metric_name: CPUUtilization
            dimensions:
              - DBInstanceIdentifier: your-rds-instance
          - metric_name: DatabaseConnections
            dimensions:
              - DBInstanceIdentifier: your-rds-instance
          - metric_name: FreeableMemory
            dimensions:
              - DBInstanceIdentifier: your-rds-instance
          - metric_name: ReadLatency
            dimensions:
              - DBInstanceIdentifier: your-rds-instance
          - metric_name: WriteLatency
            dimensions:
              - DBInstanceIdentifier: your-rds-instance
          - metric_name: FreeStorageSpace
            dimensions:
              - DBInstanceIdentifier: your-rds-instance

service:
  pipelines:
    metrics:
      receivers: [otlp, awscloudwatch]
      processors: [resource, batch]
      exporters: [otlp_http]`;

  const rdsDockerEnv = `# Add to your otel-collector service in docker-compose.yml
environment:
  - AWS_ACCESS_KEY_ID=YOUR_KEY
  - AWS_SECRET_ACCESS_KEY=YOUR_SECRET
  - AWS_REGION=ap-south-1`;

  const codepipelineReceiver = `receivers:
  awscloudwatch:
    region: ap-south-1
    logs:
      poll_interval: 1m
      groups:
        named:
          /aws/codepipeline/your-pipeline-name: {}
    metrics:
      poll_interval: 2m
      named:
        AWS/CodePipeline:
          - metric_name: PipelineExecutionDuration
            dimensions:
              - PipelineName: your-pipeline-name
          - metric_name: FailedPipelineExecutions
            dimensions:
              - PipelineName: your-pipeline-name
          - metric_name: SucceededPipelineExecutions
            dimensions:
              - PipelineName: your-pipeline-name

service:
  pipelines:
    metrics:
      receivers: [otlp, awscloudwatch]
      processors: [resource, batch]
      exporters: [otlp_http]
    logs:
      receivers: [otlp, awscloudwatch]
      processors: [resource, batch]
      exporters: [otlp_http]`;

  const tabs = [
    { id: 'postgres' as const, label: 'PostgreSQL / MySQL', icon: Database },
    { id: 'rds' as const, label: 'AWS RDS', icon: Database },
    { id: 'codepipeline' as const, label: 'AWS CodePipeline', icon: Cloud },
  ];

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-base font-semibold text-foreground">Advanced sources</h2>
        <p className="text-xs text-muted-foreground mt-0.5">
          Pull metrics and logs from databases and CI/CD pipelines — no code changes needed in your app.
          Add these receivers to your <code className="bg-muted px-1 rounded">otel-collector.yaml</code>.
        </p>
      </div>

      {/* Tab bar */}
      <div className="flex gap-1 flex-wrap">
        {tabs.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={cn(
              'flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium border transition-colors',
              tab === id
                ? 'border-primary bg-primary/10 text-primary'
                : 'border-border bg-transparent text-muted-foreground hover:bg-accent hover:text-foreground',
            )}
          >
            <Icon size={11} />
            {label}
          </button>
        ))}
      </div>

      {tab === 'postgres' && (
        <div className="space-y-4">
          <div className="rounded-lg border border-border bg-card p-4 text-xs text-muted-foreground space-y-1.5">
            <p className="font-semibold text-foreground text-sm">What you get</p>
            <p>The <code className="bg-muted px-1 rounded">postgresql</code> receiver scrapes your database every 30 s and sends:</p>
            <ul className="list-disc list-inside space-y-0.5 mt-1">
              <li>Active connections &amp; connection pool utilisation</li>
              <li>Commits, rollbacks, and deadlocks per second</li>
              <li>Rows inserted / updated / deleted / fetched</li>
              <li>Cache hit ratio (buffer hits vs disk reads)</li>
              <li>Table sizes and index sizes</li>
            </ul>
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              1. Add the resource processor (tags data to your vertical)
            </p>
            <CodeBlock code={resourceProcessor} language="yaml" />
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              2. Add the postgresql receiver and update your pipelines
            </p>
            <CodeBlock code={postgresReceiver} language="yaml" />
          </div>

          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 text-xs text-emerald-700 dark:text-emerald-400 space-y-1">
            <p className="font-semibold">Works with MySQL too</p>
            <p className="text-emerald-700/80 dark:text-emerald-300/80">
              Replace <code className="font-mono bg-muted/40 px-1 rounded">postgresql:</code> with{' '}
              <code className="font-mono bg-muted/40 px-1 rounded">mysql:</code> and set{' '}
              <code className="font-mono bg-muted/40 px-1 rounded">endpoint: host.docker.internal:3306</code>.
              All other fields are the same.
            </p>
          </div>
        </div>
      )}

      {tab === 'rds' && (
        <div className="space-y-4">
          <div className="rounded-lg border border-border bg-card p-4 text-xs text-muted-foreground space-y-1.5">
            <p className="font-semibold text-foreground text-sm">What you get</p>
            <p>Pulls CloudWatch metrics from your RDS instance every minute:</p>
            <ul className="list-disc list-inside space-y-0.5 mt-1">
              <li>CPU utilisation &amp; freeable memory</li>
              <li>Active database connections</li>
              <li>Read and write latency (ms)</li>
              <li>Free storage space</li>
            </ul>
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              1. Expose AWS credentials to the collector container
            </p>
            <CodeBlock code={rdsDockerEnv} language="yaml" />
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              2. Add the resource processor (same as above)
            </p>
            <CodeBlock code={resourceProcessor.replace('value: "postgres"', 'value: "rds"')} language="yaml" />
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              3. Add the awscloudwatch receiver
            </p>
            <CodeBlock code={rdsReceiver} language="yaml" />
          </div>

          <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-700 dark:text-amber-400 space-y-1">
            <p className="font-semibold">IAM permissions required</p>
            <p className="text-amber-700/80 dark:text-amber-300/80">
              The AWS credentials need <code className="font-mono bg-muted/40 px-1 rounded">cloudwatch:GetMetricData</code> and{' '}
              <code className="font-mono bg-muted/40 px-1 rounded">cloudwatch:ListMetrics</code> on the RDS namespace.
            </p>
          </div>
        </div>
      )}

      {tab === 'codepipeline' && (
        <div className="space-y-4">
          <div className="rounded-lg border border-border bg-card p-4 text-xs text-muted-foreground space-y-1.5">
            <p className="font-semibold text-foreground text-sm">What you get</p>
            <p>Polls CloudWatch every 2 minutes for pipeline health:</p>
            <ul className="list-disc list-inside space-y-0.5 mt-1">
              <li>Pipeline execution duration (trend over time)</li>
              <li>Failed and succeeded execution counts</li>
              <li>Full pipeline execution logs (stages, actions, errors)</li>
            </ul>
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              1. Expose AWS credentials to the collector container
            </p>
            <CodeBlock code={rdsDockerEnv} language="yaml" />
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              2. Add the resource processor
            </p>
            <CodeBlock
              code={resourceProcessor
                .replace('value: "postgres"        # change per source', 'value: "codepipeline"')
                .replace('value: "HIGH"', 'value: "MEDIUM"')}
              language="yaml"
            />
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              3. Add the awscloudwatch receiver
            </p>
            <CodeBlock code={codepipelineReceiver} language="yaml" />
          </div>

          <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-700 dark:text-amber-400 space-y-1">
            <p className="font-semibold">IAM permissions required</p>
            <p className="text-amber-700/80 dark:text-amber-300/80">
              Add <code className="font-mono bg-muted/40 px-1 rounded">cloudwatch:GetMetricData</code>,{' '}
              <code className="font-mono bg-muted/40 px-1 rounded">cloudwatch:ListMetrics</code>, and{' '}
              <code className="font-mono bg-muted/40 px-1 rounded">logs:FilterLogEvents</code> for the{' '}
              <code className="font-mono bg-muted/40 px-1 rounded">AWS/CodePipeline</code> namespace.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
