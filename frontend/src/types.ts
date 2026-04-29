// ── Org / Auth ────────────────────────────────────────────────────────────────

export interface UserData {
  id: string;
  email: string;
  name?: string;
  role: string;
  is_super_admin: boolean;
  org_id: string;
}

// ── Services ──────────────────────────────────────────────────────────────────

export interface Vertical {
  id: string;
  name: string;
  description?: string;
  org_id: string;
  timezone: string;
  created_at: string;
  service_count?: number;
}

export interface Service {
  id: string;
  name: string;
  description?: string;
  environment: string;
  sensitivity: 'LOW' | 'MEDIUM' | 'HIGH';
  otel_endpoint?: string;
  ingest_token_hint?: string;
  last_seen_at?: string;
  created_at: string;
  open_incident_count?: number;
  status?: 'healthy' | 'degraded' | 'critical';
}

export interface CreatedService extends Service {
  ingest_token: string;
  otel_config_yaml: string;
}

// ── Incidents ─────────────────────────────────────────────────────────────────

export interface RankedCause {
  cause: string;
  confidence: number;
  evidence: string;
  fix_command?: string;
}

export interface Incident {
  id: string;
  service_id: string;
  service_name?: string;
  status: 'open' | 'investigating' | 'resolved' | 'false_positive';
  severity: 'critical' | 'high' | 'medium' | 'low';
  llm_summary?: string;
  ranked_causes?: RankedCause[];
  correlated_signals?: any;
  code_context?: any;
  opened_at: string;
  resolved_at?: string;
  mttr_minutes?: number;
}

export interface FeedbackAction {
  action: 'CONFIRMED' | 'DISMISSED' | 'FIXED' | 'SNOOZED';
  actual_root_cause?: string;
  confidence?: number;
}

// ── Anomaly Events ────────────────────────────────────────────────────────────

export interface AnomalyEvent {
  id: string;
  service_id: string;
  metric_name: string;
  z_score: number;
  observed_value: number;
  expected_value: number;
  detected_at: string;
  resolved_at?: string;
  escalated: boolean;
  incident_id?: string;
}

// ── Dashboard ─────────────────────────────────────────────────────────────────

export interface DashboardKpis {
  active_services: number;
  open_incidents: number;
  total_incidents_7d: number;
  avg_mttr_minutes: number;
  root_cause_accuracy: number;
}

export interface HourlyPoint {
  hour: string;
  error_rate: number;
  incident_count: number;
}

export interface ServiceHealth {
  service_id: string;
  service_name: string;
  environment: string;
  status: 'healthy' | 'degraded' | 'critical';
  open_incidents: number;
  error_rate: number;
  last_seen_at?: string;
}

export interface DashboardData {
  kpis: DashboardKpis;
  hourly_chart: HourlyPoint[];
  service_health: ServiceHealth[];
  recent_incidents: Incident[];
}

// ── GitHub integrations & commit reviews ──────────────────────────────────────

export interface VerticalIntegration {
  id: string;
  vertical_id: string;
  repo_full_name: string;   // "owner/repo"
  branch: string;
  last_synced_at?: string;
  created_at: string;
}

export type ReviewSeverity = 'CRITICAL' | 'WARNING' | 'INFO' | 'CLEAN';

export interface ReviewFinding {
  category: 'security' | 'unusual_patterns' | 'performance' | 'code_quality';
  severity: ReviewSeverity;
  title: string;
  description: string;
  file_path?: string;
  recommendation: string;
}

export interface CommitReview {
  id: string;
  integration_id: string;
  vertical_id: string;
  commit_sha: string;
  commit_message?: string;
  author?: string;
  branch?: string;
  repo_full_name?: string;
  commit_url?: string;
  pr_number?: number;
  files_changed: number;
  lines_added: number;
  lines_deleted: number;
  summary?: string;
  findings?: ReviewFinding[];
  severity: ReviewSeverity;
  confidence?: number;
  reviewed_at: string;
}

// ── Maintenance Windows ───────────────────────────────────────────────────────

export interface MaintenanceWindow {
  id: string;
  org_id: string;
  service_id: string | null;
  name: string;
  starts_at: string;
  ends_at: string;
  recurrence: 'daily' | 'weekly' | null;
  is_active: boolean;
  created_by: string | null;
  created_at: string;
}

// ── Baselines ─────────────────────────────────────────────────────────────────

export interface BaselineRow {
  id: string;
  service_id: string;
  metric_name: string;
  weekday: number;
  hour: number;
  minute_bucket: number;
  p50: number;
  p95: number;
  std_dev: number;
  sample_count: number;
  last_updated: string;
}
