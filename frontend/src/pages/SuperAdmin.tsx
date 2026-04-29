import { useState } from 'react';
import { toast } from '@/lib/toast';
import {
  useSuperAdminOrgs,
  useSuperAdminPlans,
  useSuperAdminOrgUsers,
  useUpdateOrgPlan,
  usePromoteUser,
  useSuperAdminUpdateRole,
  type SuperAdminOrg,
} from '@/hooks/useApi';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog';
import { ChevronRight, Building2, Users, Server, Layers } from 'lucide-react';

function PlanBadge({ plan }: { plan: string }) {
  const colors: Record<string, string> = {
    FREE: 'bg-muted text-muted-foreground',
    PRO: 'bg-blue-500/10 text-blue-600 border-blue-500/20',
    ENTERPRISE: 'bg-purple-500/10 text-purple-600 border-purple-500/20',
  };
  return (
    <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${colors[plan] ?? colors.FREE}`}>
      {plan}
    </span>
  );
}

function OrgDetailDialog({ org }: { org: SuperAdminOrg }) {
  const [open, setOpen] = useState(false);
  const { data: plans = [] } = useSuperAdminPlans();
  const { data: users = [], isLoading: usersLoading } = useSuperAdminOrgUsers(open ? org.id : undefined);
  const updatePlan = useUpdateOrgPlan();
  const promote = usePromoteUser();
  const updateRole = useSuperAdminUpdateRole();

  async function handlePlanChange(planId: string) {
    try {
      await updatePlan.mutateAsync({ orgId: org.id, planId });
      toast.success('Plan updated');
    } catch (e: any) {
      toast.error(e?.detail || 'Failed to update plan');
    }
  }

  async function handlePromote(userId: string, isSuperAdmin: boolean) {
    try {
      await promote.mutateAsync({ userId, isSuperAdmin });
      toast.success(isSuperAdmin ? 'Promoted to super admin' : 'Super admin revoked');
    } catch (e: any) {
      toast.error(e?.detail || 'Failed');
    }
  }

  async function handleRoleChange(userId: string, role: string) {
    try {
      await updateRole.mutateAsync({ userId, role });
      toast.success('Role updated');
    } catch (e: any) {
      toast.error(e?.detail || 'Failed');
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm" className="gap-1 text-xs">
          Manage <ChevronRight size={12} />
        </Button>
      </DialogTrigger>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Building2 size={16} />
            {org.name}
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-5">
          {/* Plan section */}
          <div className="space-y-2">
            <h3 className="text-sm font-medium">Plan</h3>
            <div className="flex items-center gap-3">
              <Select defaultValue={org.plan_id} onValueChange={handlePlanChange} disabled={updatePlan.isPending}>
                <SelectTrigger className="w-48">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {plans.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name} — {p.vertical_limit === -1 ? '∞' : p.vertical_limit} verticals, {p.service_limit_per_vertical === -1 ? '∞' : p.service_limit_per_vertical} services/vertical
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <span className="text-xs text-muted-foreground">Current: <PlanBadge plan={org.plan_name} /></span>
            </div>
          </div>

          {/* Users section */}
          <div className="space-y-2">
            <h3 className="text-sm font-medium">Users ({org.user_count})</h3>
            {usersLoading ? (
              <div className="space-y-2">
                {[...Array(3)].map((_, i) => (
                  <div key={i} className="h-10 rounded bg-muted animate-pulse" />
                ))}
              </div>
            ) : (
              <div className="space-y-1.5 max-h-72 overflow-y-auto pr-1">
                {users.map((u) => (
                  <div key={u.id} className="flex items-center justify-between py-2 px-3 rounded-lg border border-border bg-card text-sm">
                    <div>
                      <span className="font-medium">{u.name}</span>
                      <span className="text-muted-foreground ml-2 text-xs">{u.email}</span>
                      {u.is_super_admin && (
                        <Badge variant="destructive" className="ml-2 text-[10px]">Super Admin</Badge>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <Select
                        defaultValue={u.role}
                        onValueChange={(role) => handleRoleChange(u.id, role)}
                      >
                        <SelectTrigger className="h-7 text-xs w-28">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="OWNER">Owner</SelectItem>
                          <SelectItem value="ADMIN">Admin</SelectItem>
                          <SelectItem value="MEMBER">Member</SelectItem>
                          <SelectItem value="VIEWER">Viewer</SelectItem>
                        </SelectContent>
                      </Select>
                      <button
                        className={`text-xs underline ${u.is_super_admin ? 'text-destructive' : 'text-blue-500'}`}
                        onClick={() => handlePromote(u.id, !u.is_super_admin)}
                        disabled={promote.isPending}
                      >
                        {u.is_super_admin ? 'Revoke SA' : 'Make SA'}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function StatChip({ icon: Icon, value, label }: { icon: any; value: number; label: string }) {
  return (
    <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
      <Icon size={12} />
      <span className="font-medium text-foreground">{value}</span>
      <span>{label}</span>
    </div>
  );
}

export default function SuperAdminPage() {
  const { data: orgs = [], isLoading } = useSuperAdminOrgs();

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Super Admin</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Manage all organizations, plans, and users across the platform.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between text-base">
            Organizations
            <span className="text-sm font-normal text-muted-foreground">{orgs.length} total</span>
          </CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="space-y-3">
              {[...Array(4)].map((_, i) => (
                <div key={i} className="h-14 rounded-lg bg-muted animate-pulse" />
              ))}
            </div>
          ) : orgs.length === 0 ? (
            <p className="text-sm text-muted-foreground py-4 text-center">No organizations found.</p>
          ) : (
            <div className="divide-y divide-border">
              {orgs.map((org) => (
                <div key={org.id} className="flex items-center justify-between py-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium">{org.name}</span>
                      <PlanBadge plan={org.plan_name} />
                    </div>
                    <div className="flex items-center gap-4">
                      <StatChip icon={Users} value={org.user_count} label="users" />
                      <StatChip icon={Layers} value={org.vertical_count} label="verticals" />
                      <StatChip icon={Server} value={org.service_count} label="services" />
                    </div>
                  </div>
                  <OrgDetailDialog org={org} />
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
