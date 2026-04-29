import React, { useState } from 'react';
import { toast } from '@/lib/toast';
import { useNavigate } from 'react-router-dom';
import { useCreateVertical } from '../hooks/useApi';
import { useVertical } from '../hooks/useVertical';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Layers, ArrowRight, Radio } from 'lucide-react';

export default function OnboardingPage() {
  const navigate = useNavigate();
  const { setActiveVertical } = useVertical();
  const createVertical = useCreateVertical();

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [error, setError] = useState('');

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    const trimmed = name.trim();
    if (!trimmed) { setError('Vertical name is required.'); return; }

    try {
      const res = await createVertical.mutateAsync({ name: trimmed, description: description.trim() || undefined });
      const vertical = res.data;
      setActiveVertical(vertical);
      toast.success(`Vertical "${vertical.name}" created`, {
        description: 'Send OTel data with service.namespace matching this name to register services.',
      });
      navigate('/');
    } catch (e: any) {
      setError(e.message ?? 'Failed to create vertical.');
    }
  }

  return (
    <div className="min-h-[60vh] flex items-center justify-center">
      <div className="w-full max-w-md space-y-8">
        {/* Logo mark */}
        <div className="text-center space-y-3">
          <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 mx-auto flex items-center justify-center">
            <Radio size={22} className="text-white" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold">Create your first vertical</h1>
            <p className="text-sm text-muted-foreground mt-1">
              A vertical is a logical group (e.g. "Payments", "Auth", "Realtime").
              Services auto-register once your OTel Collector sends data.
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 bg-card border border-border rounded-xl p-6">
          <div className="space-y-1.5">
            <label className="text-sm font-medium">Vertical name</label>
            <div className="relative">
              <Layers size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
              <Input
                autoFocus
                value={name}
                onChange={e => { setName(e.target.value); setError(''); }}
                placeholder="e.g. Payments"
                className="pl-8"
                maxLength={255}
              />
            </div>
            <p className="text-[11px] text-muted-foreground">
              Must match <code className="bg-muted px-1 rounded">service.namespace</code> in your OTel SDK exactly (case-sensitive).
            </p>
          </div>

          <div className="space-y-1.5">
            <label className="text-sm font-medium text-muted-foreground">Description <span className="font-normal">(optional)</span></label>
            <Input
              value={description}
              onChange={e => setDescription(e.target.value)}
              placeholder="What services live here?"
              maxLength={500}
            />
          </div>

          {error && (
            <p className="text-xs text-destructive bg-destructive/10 rounded-md px-3 py-2">{error}</p>
          )}

          <Button
            type="submit"
            className="w-full"
            loading={createVertical.isPending}
          >
            Create vertical
            <ArrowRight size={14} className="ml-1" />
          </Button>
        </form>

        <p className="text-center text-xs text-muted-foreground">
          You can create more verticals later from the vertical switcher in the top bar.
        </p>
      </div>
    </div>
  );
}
