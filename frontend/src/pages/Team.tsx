import { useState } from 'react';
import { toast } from '@/lib/toast';
import { useVertical } from '@/hooks/useVertical';
import { useAuth } from '@/hooks/useAuth';
import {
  useVerticalMembers,
  useOrgUsers,
  useAddVerticalMember,
  useUpdateMemberRole,
  useRemoveVerticalMember,
  useInviteUser,
  type VerticalMember,
  type InviteUserResult,
} from '@/hooks/useApi';

import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import { UserPlus, Trash2, Mail } from 'lucide-react';

const ROLE_COLORS: Record<string, string> = {
  ADMIN: 'bg-blue-500/10 text-blue-600 border-blue-500/20',
  MEMBER: 'bg-green-500/10 text-green-600 border-green-500/20',
  VIEWER: 'bg-muted text-muted-foreground',
};

function InviteUserDialog({ verticalId }: { verticalId: string }) {
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<'form' | 'sent'>('form');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [name, setName] = useState('');
  const [role, setRole] = useState('MEMBER');
  const [result, setResult] = useState<InviteUserResult | null>(null);
  const invite = useInviteUser();

  function handleClose(v: boolean) {
    if (!v) { setStep('form'); setEmail(''); setPhone(''); setName(''); setRole('MEMBER'); setResult(null); }
    setOpen(v);
  }

  async function handleInvite() {
    try {
      const data = await invite.mutateAsync({ email, name, role, phone: phone || undefined, vertical_id: verticalId });
      setResult(data);
      setStep('sent');
    } catch (e: any) {
      toast.error(e?.detail || 'Failed to send invitation');
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogTrigger asChild>
        <button className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground border border-border rounded-md px-3 py-1.5 transition-colors">
          <Mail size={13} />
          Invite new user
        </button>
      </DialogTrigger>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Invite user to org</DialogTitle>
        </DialogHeader>

        {step === 'sent' && result ? (
          <div className="space-y-4 pt-1">
            <div className="flex items-start gap-3 p-3 rounded-lg bg-green-500/10 border border-green-500/20">
              <div className="mt-0.5 size-5 rounded-full bg-green-500/20 flex items-center justify-center flex-shrink-0">
                <Mail size={11} className="text-green-400" />
              </div>
              <div>
                <p className="text-sm font-medium text-green-400">Invitation sent</p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  OTP sent to <strong className="text-foreground">{email}</strong>
                  {result.phone_required && (
                    <> and phone number</>
                  )}.
                  {!result.email_sent && (
                    <span className="block text-yellow-400 mt-1">
                      Email delivery failed — check SMTP config. The invite link is still active.
                    </span>
                  )}
                </p>
              </div>
            </div>
            <p className="text-xs text-muted-foreground">
              The user will receive a verification code and a link to set their own password. The invite expires in 30 minutes.
            </p>
            <Button className="w-full" onClick={() => handleClose(false)}>Done</Button>
          </div>
        ) : (
          <div className="space-y-4 pt-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Full name</label>
              <Input value={name} onChange={e => setName(e.target.value)} placeholder="Jane Smith" />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Email</label>
              <Input type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="jane@company.com" />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Phone <span className="text-muted-foreground/60 font-normal">(optional — for SMS OTP)</span>
              </label>
              <Input type="tel" value={phone} onChange={e => setPhone(e.target.value)} placeholder="+1 555 000 0000" />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Org role</label>
              <Select value={role} onValueChange={setRole}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="ADMIN">Admin</SelectItem>
                  <SelectItem value="MEMBER">Member</SelectItem>
                  <SelectItem value="VIEWER">Viewer</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <Button
              className="w-full"
              onClick={handleInvite}
              disabled={!email || !name || invite.isPending}
            >
              {invite.isPending ? 'Sending invite…' : 'Send invitation'}
            </Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function AddMemberDialog({ verticalId }: { verticalId: string }) {
  const [open, setOpen] = useState(false);
  const [selectedUserId, setSelectedUserId] = useState('');
  const [role, setRole] = useState('MEMBER');
  const { data: orgUsers = [] } = useOrgUsers();
  const { data: members = [] } = useVerticalMembers(verticalId);
  const addMember = useAddVerticalMember(verticalId);

  const assignedIds = new Set(members.map((m) => m.user_id));
  const available = orgUsers.filter((u) => !assignedIds.has(u.id) && u.role === 'MEMBER' || u.role === 'VIEWER' ? !assignedIds.has(u.id) : false);

  const handleAdd = async () => {
    if (!selectedUserId) return;
    try {
      await addMember.mutateAsync({ user_id: selectedUserId, role });
      toast.success('Member added');
      setOpen(false);
      setSelectedUserId('');
      setRole('MEMBER');
    } catch (e: any) {
      toast.error(e?.detail || 'Failed to add member');
    }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" className="gap-1.5">
          <UserPlus size={14} />
          Add member
        </Button>
      </DialogTrigger>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Add member to vertical</DialogTitle>
        </DialogHeader>
        <div className="space-y-4 pt-2">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-muted-foreground">User</label>
            <Select value={selectedUserId} onValueChange={setSelectedUserId}>
              <SelectTrigger>
                <SelectValue placeholder="Select a user…" />
              </SelectTrigger>
              <SelectContent>
                {orgUsers
                  .filter((u) => !assignedIds.has(u.id) && u.role !== 'OWNER' && u.role !== 'ADMIN')
                  .map((u) => (
                    <SelectItem key={u.id} value={u.id}>
                      {u.name} ({u.email})
                    </SelectItem>
                  ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-muted-foreground">Role</label>
            <Select value={role} onValueChange={setRole}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ADMIN">Admin — can manage members</SelectItem>
                <SelectItem value="MEMBER">Member — can view and act</SelectItem>
                <SelectItem value="VIEWER">Viewer — read only</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <Button className="w-full" onClick={handleAdd} disabled={!selectedUserId || addMember.isPending}>
            {addMember.isPending ? 'Adding…' : 'Add member'}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function MemberRow({ member, verticalId }: { member: VerticalMember; verticalId: string }) {
  const updateRole = useUpdateMemberRole(verticalId);
  const remove = useRemoveVerticalMember(verticalId);

  const handleRoleChange = async (newRole: string) => {
    try {
      await updateRole.mutateAsync({ userId: member.user_id, role: newRole });
      toast.success('Role updated');
    } catch (e: any) {
      toast.error(e?.detail || 'Failed to update role');
    }
  };

  const handleRemove = async () => {
    try {
      await remove.mutateAsync(member.user_id);
      toast.success('Member removed');
    } catch (e: any) {
      toast.error(e?.detail || 'Failed to remove member');
    }
  };

  return (
    <div className="flex items-center justify-between py-3 px-4 rounded-lg border border-border bg-card hover:bg-accent/30 transition-colors">
      <div className="flex items-center gap-3">
        <div className="size-8 rounded-full bg-primary/10 flex items-center justify-center text-xs font-semibold text-primary">
          {member.name.charAt(0).toUpperCase()}
        </div>
        <div>
          <p className="text-sm font-medium">{member.name}</p>
          <p className="text-xs text-muted-foreground">{member.email}</p>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <Select value={member.role} onValueChange={handleRoleChange} disabled={updateRole.isPending}>
          <SelectTrigger className="h-7 text-xs w-28">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="ADMIN">Admin</SelectItem>
            <SelectItem value="MEMBER">Member</SelectItem>
            <SelectItem value="VIEWER">Viewer</SelectItem>
          </SelectContent>
        </Select>
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7 text-muted-foreground hover:text-destructive"
          onClick={handleRemove}
          disabled={remove.isPending}
        >
          <Trash2 size={13} />
        </Button>
      </div>
    </div>
  );
}

export default function TeamPage() {
  const { activeVertical } = useVertical();
  const { user } = useAuth();
  const { data: members = [], isLoading } = useVerticalMembers(activeVertical?.id);

  const canManage = user?.role === 'OWNER' || user?.role === 'ADMIN';

  if (!activeVertical) {
    return (
      <div className="text-center py-16 text-muted-foreground text-sm">
        Select a vertical to manage its team.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">Team — {activeVertical.name}</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Manage who can access this vertical and their roles.
          </p>
        </div>
        {canManage && (
          <div className="flex items-center gap-2">
            <InviteUserDialog verticalId={activeVertical.id} />
            <AddMemberDialog verticalId={activeVertical.id} />
          </div>
        )}
      </div>

      {isLoading ? (
        <div className="space-y-2">
          {[...Array(3)].map((_, i) => (
            <div key={i} className="h-14 rounded-lg border border-border bg-card animate-pulse" />
          ))}
        </div>
      ) : members.length === 0 ? (
        <div className="text-center py-16 border border-dashed border-border rounded-xl">
          <p className="text-sm text-muted-foreground">No members assigned to this vertical.</p>
          {canManage && (
            <p className="text-xs text-muted-foreground mt-1">
              Org-level Owners and Admins always have access — add Members and Viewers here.
            </p>
          )}
        </div>
      ) : (
        <div className="space-y-2">
          {members.map((m) => (
            <MemberRow key={m.id} member={m} verticalId={activeVertical.id} />
          ))}
        </div>
      )}
    </div>
  );
}
