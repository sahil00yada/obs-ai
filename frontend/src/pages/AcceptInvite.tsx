import { useState } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { useAcceptInvite } from '@/hooks/useApi';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { toast } from '@/lib/toast';

export default function AcceptInvitePage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get('token') ?? '';

  const [emailOtp, setEmailOtp] = useState('');
  const [phoneOtp, setPhoneOtp] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [done, setDone] = useState(false);

  const accept = useAcceptInvite();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (password !== confirm) {
      toast.error('Passwords do not match');
      return;
    }
    if (password.length < 8) {
      toast.error('Password must be at least 8 characters');
      return;
    }
    try {
      await accept.mutateAsync({
        invite_token: token,
        email_otp: emailOtp,
        phone_otp: phoneOtp || undefined,
        password,
      });
      setDone(true);
    } catch (e: any) {
      toast.error(e?.detail || 'Verification failed');
    }
  }

  if (!token) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center p-6">
        <div className="text-center space-y-2">
          <p className="text-sm text-muted-foreground">Invalid or missing invite link.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-6">
      <div className="w-full max-w-sm space-y-6">
        {/* Logo */}
        <div className="text-center space-y-1">
          <div className="size-10 rounded-xl bg-primary flex items-center justify-center mx-auto mb-3">
            <span className="text-primary-foreground font-bold text-lg">O</span>
          </div>
          <h1 className="text-xl font-semibold">Accept your invitation</h1>
          <p className="text-sm text-muted-foreground">
            Enter the verification code(s) sent to your email and phone, then set your password.
          </p>
        </div>

        {done ? (
          <div className="space-y-4 text-center">
            <div className="p-4 rounded-xl bg-green-500/10 border border-green-500/20">
              <p className="text-sm font-medium text-green-400">Account created!</p>
              <p className="text-xs text-muted-foreground mt-1">You can now log in with your email and password.</p>
            </div>
            <Button className="w-full" onClick={() => navigate('/login')}>
              Go to login
            </Button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Email verification code</label>
              <Input
                required
                value={emailOtp}
                onChange={e => setEmailOtp(e.target.value)}
                placeholder="6-digit code from email"
                maxLength={6}
                inputMode="numeric"
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Phone verification code{' '}
                <span className="text-muted-foreground/60 font-normal">(if you provided a phone number)</span>
              </label>
              <Input
                value={phoneOtp}
                onChange={e => setPhoneOtp(e.target.value)}
                placeholder="6-digit code from SMS"
                maxLength={6}
                inputMode="numeric"
              />
            </div>

            <div className="pt-2 border-t border-border space-y-3">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Set your password</label>
                <Input
                  required
                  type="password"
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  placeholder="At least 8 characters"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Confirm password</label>
                <Input
                  required
                  type="password"
                  value={confirm}
                  onChange={e => setConfirm(e.target.value)}
                  placeholder="Repeat password"
                />
              </div>
            </div>

            <Button type="submit" className="w-full" disabled={!emailOtp || !password || accept.isPending}>
              {accept.isPending ? 'Verifying…' : 'Verify & create account'}
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
