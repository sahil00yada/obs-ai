import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { toast } from '@/lib/toast';
import { Radio } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';

export default function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [orgName, setOrgName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      await register(orgName, email, password);
      toast.success('Workspace created!', { description: 'Let\'s set up your first service.' });
      navigate('/onboarding');
    } catch (err: any) {
      const msg = err?.message ?? 'Registration failed';
      toast.error('Could not create account', { description: msg });
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-4">
      <div className="w-full max-w-sm space-y-8">
        <div className="flex flex-col items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center shadow-md">
            <Radio size={18} className="text-white" />
          </div>
          <div className="text-center">
            <h1 className="text-xl font-semibold text-foreground">Create workspace</h1>
            <p className="text-sm text-muted-foreground mt-0.5">Start monitoring in minutes</p>
          </div>
        </div>

        <div className="bg-card border border-border rounded-xl p-6 shadow-sm">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Organization name</label>
              <Input required value={orgName} onChange={e => setOrgName(e.target.value)}
                placeholder="Acme Corp" />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Work email</label>
              <Input type="email" autoComplete="email" required value={email}
                onChange={e => setEmail(e.target.value)} placeholder="you@company.com" />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Password</label>
              <Input type="password" autoComplete="new-password" required minLength={8}
                value={password} onChange={e => setPassword(e.target.value)} placeholder="Min. 8 chars" />
            </div>
            <Button type="submit" className="w-full mt-2" loading={loading}>
              Create workspace
            </Button>
          </form>
        </div>

        <p className="text-center text-xs text-muted-foreground">
          Already have an account?{' '}
          <Link to="/login" className="text-primary hover:underline font-medium">Sign in</Link>
        </p>
      </div>
    </div>
  );
}
