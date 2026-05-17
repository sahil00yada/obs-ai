import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import type {
  DashboardData,
  Incident,
  FeedbackAction,
  Service,
  CreatedService,
  Vertical,
  BaselineRow,
  VerticalIntegration,
  CommitReview,
  MaintenanceWindow,
} from '../types';

// ── Base fetch helper ─────────────────────────────────────────────────────────

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem('obs_token');

  const res = await fetch(path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });

  if (res.status === 401) {
    localStorage.removeItem('obs_token');
    localStorage.removeItem('obs_user');
    window.location.href = '/login';
    throw new Error('Unauthorized');
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error((body as any).detail || `HTTP ${res.status}`);
  }

  if (res.status === 204 || res.headers.get('content-length') === '0') {
    return undefined as unknown as T;
  }

  return res.json();
}

// ── Dashboard ─────────────────────────────────────────────────────────────────

export function useDashboard(verticalId?: string) {
  const qs = new URLSearchParams();
  if (verticalId) qs.set('vertical_id', verticalId);
  return useQuery<DashboardData>({
    queryKey: ['dashboard', verticalId],
    queryFn: () => apiFetch(`/api/dashboard?${qs}`),
    refetchInterval: 15_000,
    enabled: !!verticalId,
  });
}

// ── Incidents ─────────────────────────────────────────────────────────────────

export function useIncidents(params?: { vertical_id?: string; status?: string; service_id?: string; limit?: number; offset?: number }) {
  const qs = new URLSearchParams();
  if (params?.vertical_id) qs.set('vertical_id', params.vertical_id);
  if (params?.status && params.status !== 'all') qs.set('status', params.status);
  if (params?.service_id) qs.set('service_id', params.service_id);
  if (params?.limit) qs.set('limit', String(params.limit));
  if (params?.offset) qs.set('offset', String(params.offset));

  return useQuery<{ incidents: Incident[]; total: number }>({
    queryKey: ['incidents', params],
    queryFn: () => apiFetch(`/v1/incidents?${qs}`),
    enabled: !!params?.vertical_id,
  });
}

export function useIncident(id: string | null) {
  return useQuery<Incident>({
    queryKey: ['incident', id],
    queryFn: () => apiFetch(`/v1/incidents/${id}`),
    enabled: !!id,
    // Poll every 5s while RCA is still in progress (summary ends with "…")
    refetchInterval: (query) => {
      const summary = (query.state.data as any)?.llm_summary ?? '';
      return summary.endsWith('…') ? 5000 : false;
    },
  });
}

export function useUpdateIncidentStatus() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      apiFetch(`/v1/incidents/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['incidents'] });
      qc.invalidateQueries({ queryKey: ['incident'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
}

export function useSubmitFeedback() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, feedback }: { id: string; feedback: FeedbackAction }) =>
      apiFetch(`/v1/incidents/${id}/feedback`, { method: 'POST', body: JSON.stringify(feedback) }),
    onSuccess: (_data, { id }) => {
      qc.invalidateQueries({ queryKey: ['incident', id] });
      qc.invalidateQueries({ queryKey: ['incidents'] });
    },
  });
}

export function useTriggerRca() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/v1/incidents/${id}/analyze`, { method: 'POST' }),
    onSuccess: (_data, id) => {
      qc.invalidateQueries({ queryKey: ['incident', id] });
    },
  });
}

// ── Services ──────────────────────────────────────────────────────────────────

export function useVerticals() {
  return useQuery<{ verticals: Vertical[] }>({
    queryKey: ['verticals'],
    queryFn: () => apiFetch('/v1/verticals'),
  });
}

export function useServices(params?: { vertical_id?: string; environment?: string }) {
  const qs = new URLSearchParams();
  if (params?.vertical_id) qs.set('vertical_id', params.vertical_id);
  if (params?.environment) qs.set('environment', params.environment);

  return useQuery<{ services: Service[]; total: number }>({
    queryKey: ['services', params],
    queryFn: () => apiFetch(`/v1/services?${qs}`),
    enabled: !!params?.vertical_id,
  });
}

export function useCreateVertical() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { name: string; description?: string; timezone?: string }) =>
      apiFetch<{ data: Vertical }>('/v1/verticals', { method: 'POST', body: JSON.stringify(payload) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['verticals'] }),
  });
}

export function useUpdateVertical(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { name?: string; description?: string; timezone?: string }) =>
      apiFetch<Vertical>(`/v1/verticals/${verticalId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['verticals'] }),
  });
}

export function useCreateService() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { vertical_id: string; name: string; description?: string; environment: string; sensitivity: string }) =>
      apiFetch<{ data: CreatedService }>('/v1/services', { method: 'POST', body: JSON.stringify(payload) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['services'] }),
  });
}

export function useDeleteService() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (serviceId: string) =>
      apiFetch(`/v1/services/${serviceId}`, { method: 'DELETE' }),
    onMutate: (serviceId: string) => {
      qc.setQueryData(['services'], (old: any) =>
        Array.isArray(old) ? old.filter((s: any) => s.id !== serviceId) : old
      );
    },
    onError: () => qc.invalidateQueries({ queryKey: ['services'] }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['services'] }),
  });
}

export function useRotateToken() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (serviceId: string) =>
      apiFetch<{ ingest_token: string; ingest_token_hint: string }>(`/v1/services/${serviceId}/rotate-token`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['services'] }),
  });
}

// ── Org token ─────────────────────────────────────────────────────────────────

export interface OrgTokenResponse {
  id: string;
  label: string;
  token_hint: string;
  revoked: boolean;
  created_at: string;
  last_used_at: string | null;
}

export interface OrgTokenCreateResponse extends OrgTokenResponse {
  token: string;
  otel_config_yaml: string;
}

export function useOrgToken() {
  return useQuery<OrgTokenResponse>({
    queryKey: ['org-token'],
    queryFn: () => apiFetch('/v1/org/token'),
    retry: false,                  // 404 = no token yet, don't retry
    staleTime: 60_000,
  });
}

export function useCreateOrgToken() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (label: string = 'default') =>
      apiFetch<OrgTokenCreateResponse>('/v1/org/token', {
        method: 'POST',
        body: JSON.stringify({ label }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['org-token'] }),
  });
}

export function useRotateOrgToken() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<OrgTokenCreateResponse>('/v1/org/token/rotate', { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['org-token'] }),
  });
}

// ── LLM Config ────────────────────────────────────────────────────────────────

export function useConfigureLLM() {
  return useMutation({
    mutationFn: (payload: { llm_provider: string; api_key: string }) =>
      apiFetch('/v1/org/llm-config', { method: 'PUT', body: JSON.stringify(payload) }),
  });
}

// ── Baselines ─────────────────────────────────────────────────────────────────

export function useBaselines(verticalId?: string, serviceId?: string, metricName?: string) {
  const qs = new URLSearchParams();
  if (verticalId) qs.set('vertical_id', verticalId);
  if (serviceId) qs.set('service_id', serviceId);
  if (metricName) qs.set('metric_name', metricName);

  return useQuery<{ baselines: BaselineRow[] }>({
    queryKey: ['baselines', verticalId, serviceId, metricName],
    queryFn: () => apiFetch(`/v1/baselines?${qs}`),
    enabled: !!verticalId && !!serviceId,
  });
}

// ── Test ping ─────────────────────────────────────────────────────────────────

export function useTestPing() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (serviceId: string) =>
      apiFetch<{ ok: boolean; message: string; received_at?: string }>(
        `/v1/services/${serviceId}/test-ping`, { method: 'POST' }
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['services'] }),
  });
}

// ── GitHub integrations ───────────────────────────────────────────────────────

export function useIntegrations(verticalId?: string) {
  return useQuery<VerticalIntegration[]>({
    queryKey: ['integrations', verticalId],
    queryFn: () => apiFetch(`/v1/verticals/${verticalId}/integrations`),
    enabled: !!verticalId,
  });
}

export function useConnectRepo(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { repo_full_name: string; branch: string; access_token: string }) =>
      apiFetch<VerticalIntegration>(`/v1/verticals/${verticalId}/integrations`, {
        method: 'POST', body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['integrations', verticalId] });
      qc.invalidateQueries({ queryKey: ['commit-reviews'] });
    },
  });
}

export function useDisconnectRepo(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (integrationId: string) =>
      apiFetch(`/v1/verticals/${verticalId}/integrations/${integrationId}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['integrations', verticalId] }),
  });
}

export function useSyncIntegration(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (integrationId: string) =>
      apiFetch(`/v1/verticals/${verticalId}/integrations/${integrationId}/sync`, { method: 'POST' }),
    onSuccess: () => setTimeout(() => qc.invalidateQueries({ queryKey: ['commit-reviews'] }), 3000),
  });
}

// ── Commit reviews ─────────────────────────────────────────────────────────────

export function useCommitReviews(params?: {
  vertical_id?: string;
  severity?: string;
  repo_full_name?: string;
  branch?: string;
  limit?: number;
}) {
  const qs = new URLSearchParams();
  if (params?.vertical_id) qs.set('vertical_id', params.vertical_id);
  if (params?.severity && params.severity !== 'ALL') qs.set('severity', params.severity);
  if (params?.repo_full_name) qs.set('repo_full_name', params.repo_full_name);
  if (params?.branch) qs.set('branch', params.branch);
  if (params?.limit) qs.set('limit', String(params.limit));

  return useQuery<CommitReview[]>({
    queryKey: ['commit-reviews', params],
    queryFn: () => apiFetch(`/v1/commit-reviews?${qs}`),
    enabled: !!params?.vertical_id,
    refetchInterval: 30_000,
  });
}

export function useCommitReview(id: string | null) {
  return useQuery<CommitReview>({
    queryKey: ['commit-review', id],
    queryFn: () => apiFetch(`/v1/commit-reviews/${id}`),
    enabled: !!id,
  });
}

export function useReReview() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch<CommitReview>(`/v1/commit-reviews/${id}/re-review`, { method: 'POST' }),
    onSuccess: (_data, id) => {
      qc.invalidateQueries({ queryKey: ['commit-review', id] });
      qc.invalidateQueries({ queryKey: ['commit-reviews'] });
    },
  });
}

// ── Search ────────────────────────────────────────────────────────────────────

// ── Notifications ─────────────────────────────────────────────────────────────

export interface NotificationItem {
  id: string;
  org_id: string;
  vertical_id: string | null;
  title: string;
  message: string;
  notification_type: string;
  created_at: string;
  expires_at: string;
  is_read: boolean;
}

export function useNotifications(verticalId?: string) {
  const qs = new URLSearchParams();
  if (verticalId) qs.set('vertical_id', verticalId);
  return useQuery<NotificationItem[]>({
    queryKey: ['notifications', verticalId],
    queryFn: () => apiFetch(`/v1/notifications?${qs}`),
    refetchInterval: 30_000,
  });
}

export function useMarkNotificationRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/v1/notifications/${id}/read`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}

export function useMarkAllNotificationsRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (verticalId?: string) => {
      const qs = new URLSearchParams();
      if (verticalId) qs.set('vertical_id', verticalId);
      return apiFetch(`/v1/notifications/read-all?${qs}`, { method: 'POST' });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}

// ── Pending service requests ───────────────────────────────────────────────────

export interface PendingRequest {
  id: string;
  vertical_id: string;
  service_name: string;
  service_namespace: string;
  service_sensitivity: string;
  service_description: string | null;
  status: string;
  buffered_event_count: number;
  buffer_expires_at: string;
  created_at: string;
}

export function usePendingRequests(verticalId?: string, status?: string) {
  const qs = new URLSearchParams();
  if (status) qs.set('status', status);
  return useQuery<PendingRequest[]>({
    queryKey: ['pending-requests', verticalId, status],
    queryFn: () => apiFetch(`/v1/verticals/${verticalId}/service-requests?${qs}`),
    enabled: !!verticalId,
    refetchInterval: 15_000,
  });
}

export function useApproveRequest(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ requestId, override_sensitivity, override_description }: {
      requestId: string;
      override_sensitivity?: string;
      override_description?: string;
    }) =>
      apiFetch(`/v1/verticals/${verticalId}/service-requests/${requestId}/approve`, {
        method: 'POST',
        body: JSON.stringify({ override_sensitivity, override_description }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['pending-requests', verticalId] });
      qc.invalidateQueries({ queryKey: ['services'] });
    },
  });
}

export function useRejectRequest(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (requestId: string) =>
      apiFetch(`/v1/verticals/${verticalId}/service-requests/${requestId}/reject`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['pending-requests', verticalId] }),
  });
}

export function useRevealOrgToken() {
  return useMutation({
    mutationFn: () =>
      apiFetch<{ token: string; otel_config_yaml: string }>('/v1/org/token/reveal', { method: 'GET' }),
  });
}

export function useDeleteVertical() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (verticalId: string) =>
      apiFetch(`/v1/verticals/${verticalId}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['verticals'] }),
  });
}

export function useReactivateVertical() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (verticalId: string) =>
      apiFetch(`/v1/verticals/${verticalId}/reactivate`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['verticals'] }),
  });
}

// ── IAM / Members ────────────────────────────────────────────────────────────

export interface OrgUser {
  id: string;
  email: string;
  name: string;
  role: string;
}

export interface VerticalMember {
  id: string;
  user_id: string;
  email: string;
  name: string;
  role: string;
  assigned_at: string;
}

export interface InviteUserResult {
  invite_token: string;
  email_sent: boolean;
  sms_sent: boolean;
  phone_required: boolean;
}

export function useInviteUser() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; name: string; role: string; phone?: string; vertical_id?: string }) =>
      apiFetch<InviteUserResult>('/v1/org/invite', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['org-users'] }),
  });
}

export function useAcceptInvite() {
  return useMutation({
    mutationFn: (body: { invite_token: string; email_otp: string; phone_otp?: string; password: string }) =>
      apiFetch<{ message: string; email: string }>('/v1/org/invite/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
  });
}

export function useOrgUsers() {
  return useQuery<OrgUser[]>({
    queryKey: ['org-users'],
    queryFn: () => apiFetch('/v1/org/users'),
  });
}

export function useVerticalMembers(verticalId?: string) {
  return useQuery<VerticalMember[]>({
    queryKey: ['vertical-members', verticalId],
    queryFn: () => apiFetch(`/v1/verticals/${verticalId}/members`),
    enabled: !!verticalId,
  });
}

export function useAddVerticalMember(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { user_id: string; role: string }) =>
      apiFetch<VerticalMember>(`/v1/verticals/${verticalId}/members`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['vertical-members', verticalId] }),
  });
}

export function useUpdateMemberRole(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: string }) =>
      apiFetch<VerticalMember>(`/v1/verticals/${verticalId}/members/${userId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['vertical-members', verticalId] }),
  });
}

export function useRemoveVerticalMember(verticalId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) =>
      apiFetch(`/v1/verticals/${verticalId}/members/${userId}`, { method: 'DELETE' }),
    onMutate: (userId: string) => {
      qc.setQueryData(['vertical-members', verticalId], (old: any) =>
        Array.isArray(old) ? old.filter((m: any) => m.user_id !== userId) : old
      );
    },
    onError: () => qc.invalidateQueries({ queryKey: ['vertical-members', verticalId] }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['vertical-members', verticalId] }),
  });
}

// ── Super Admin ───────────────────────────────────────────────────────────────

export interface SuperAdminOrg {
  id: string;
  name: string;
  plan_name: string;
  plan_id: string;
  user_count: number;
  vertical_count: number;
  service_count: number;
  created_at: string;
}

export interface SuperAdminPlan {
  id: string;
  name: string;
  vertical_limit: number;
  service_limit_per_vertical: number;
  notification_retention_days: number;
  buffer_retention_hours: number;
  soft_delete_grace_days: number;
  max_pending_requests_per_vertical: number;
}

export interface SuperAdminUser {
  id: string;
  email: string;
  name: string;
  role: string;
  is_super_admin: boolean;
  created_at: string;
}

export function useSuperAdminOrgs() {
  return useQuery<SuperAdminOrg[]>({
    queryKey: ['superadmin-orgs'],
    queryFn: () => apiFetch('/v1/superadmin/orgs'),
  });
}

export function useSuperAdminPlans() {
  return useQuery<SuperAdminPlan[]>({
    queryKey: ['superadmin-plans'],
    queryFn: () => apiFetch('/v1/superadmin/plans'),
  });
}

export function useSuperAdminOrgUsers(orgId?: string) {
  return useQuery<SuperAdminUser[]>({
    queryKey: ['superadmin-org-users', orgId],
    queryFn: () => apiFetch(`/v1/superadmin/orgs/${orgId}/users`),
    enabled: !!orgId,
  });
}

export function useUpdateOrgPlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ orgId, planId }: { orgId: string; planId: string }) =>
      apiFetch(`/v1/superadmin/orgs/${orgId}/plan`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ plan_id: planId }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['superadmin-orgs'] }),
  });
}

export function usePromoteUser() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, isSuperAdmin }: { userId: string; isSuperAdmin: boolean }) =>
      apiFetch(`/v1/superadmin/users/${userId}/promote`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_super_admin: isSuperAdmin }),
      }),
    onSuccess: (_, vars) =>
      qc.invalidateQueries({ queryKey: ['superadmin-org-users'] }),
  });
}

export function useSuperAdminUpdateRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: string }) =>
      apiFetch(`/v1/superadmin/users/${userId}/role`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['superadmin-org-users'] }),
  });
}

// ── Search ────────────────────────────────────────────────────────────────────

// ── Maintenance Windows ───────────────────────────────────────────────────────

export function useMaintenanceWindows() {
  return useQuery<{ data: MaintenanceWindow[] }>({
    queryKey: ['maintenance-windows'],
    queryFn: () => apiFetch('/v1/maintenance'),
    refetchInterval: 30_000,
  });
}

export function useCreateMaintenanceWindow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      name: string;
      service_id: string | null;
      starts_at: string;
      ends_at: string;
      recurrence: string | null;
    }) => apiFetch<{ data: MaintenanceWindow }>('/v1/maintenance', { method: 'POST', body: JSON.stringify(payload) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['maintenance-windows'] }),
  });
}

export function useUpdateMaintenanceWindow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...payload }: { id: string; is_active?: boolean; ends_at?: string; name?: string }) =>
      apiFetch<{ data: MaintenanceWindow }>(`/v1/maintenance/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['maintenance-windows'] }),
  });
}

export function useDeleteMaintenanceWindow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch(`/v1/maintenance/${id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['maintenance-windows'] }),
  });
}

export function useIncidentSearch(query: string) {
  return useQuery<{ results: Incident[] }>({
    queryKey: ['incident-search', query],
    queryFn: () => apiFetch(`/v1/search/incidents?q=${encodeURIComponent(query)}`),
    enabled: query.trim().length > 2,
  });
}
