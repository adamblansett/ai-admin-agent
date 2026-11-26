import { type FormEvent, useEffect, useState } from 'react';
import { KeyRound, ShieldCheck, UserPlus } from 'lucide-react';
import {
  apiGet,
  apiPost,
  setAuthToken,
  type DemoAuthInfo,
  type TokenResponse,
} from '../api/client';

interface AuthGateProps {
  offline: boolean;
  onAuthenticated: (auth: TokenResponse) => void;
}

export default function AuthGate({ offline, onAuthenticated }: AuthGateProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [demoInfo, setDemoInfo] = useState<DemoAuthInfo | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function loadDemoInfo() {
      try {
        const info = await apiGet<DemoAuthInfo>('/api/v1/auth/demo-info');
        if (!cancelled) {
          setDemoInfo(info);
        }
      } catch {
        // Ignore if backend is offline
      }
    }
    void loadDemoInfo();
    return () => {
      cancelled = true;
    };
  }, []);

  async function submitCredentials(targetEmail: string, targetPassword: string) {
    setSubmitting(true);
    setError(null);
    try {
      const payload =
        mode === 'register'
          ? await apiPost<TokenResponse>('/api/v1/auth/register', {
              name: name.trim(),
              email: targetEmail.trim(),
              password: targetPassword,
            })
          : await apiPost<TokenResponse>('/api/v1/auth/login', {
              email: targetEmail.trim(),
              password: targetPassword,
            });
      setAuthToken(payload.access_token);
      onAuthenticated(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    await submitCredentials(email, password);
  }

  async function handleDemoLogin(demoEmail: string) {
    setMode('login');
    setEmail(demoEmail);
    const resolvedPasscode = demoInfo?.demo_passcode || password;
    if (resolvedPasscode) {
      setPassword(resolvedPasscode);
      await submitCredentials(demoEmail, resolvedPasscode);
    }
  }

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">
              {mode === 'login' ? 'Sign In to Executive Workspace' : 'Create Operator Account'}
            </h2>
          </div>
          <button
            type="button"
            onClick={() => {
              setMode((cur) => (cur === 'login' ? 'register' : 'login'));
              setError(null);
            }}
            className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
          >
            <UserPlus className="h-3.5 w-3.5" />
            {mode === 'login' ? 'Register Account' : 'Back to Sign In'}
          </button>
        </div>

        <p className="mt-1.5 text-xs text-slate-600">
          All scheduling, travel, briefing, triage, and HITL approval actions require a verified
          JWT session. Approvals are attributed to your authenticated identity.
        </p>

        {offline && (
          <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
            Backend API is offline. Start FastAPI on port 8000 to sign in.
          </div>
        )}

        {error && (
          <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleFormSubmit(e)} className="mt-4 space-y-3">
          {mode === 'register' && (
            <div>
              <label htmlFor="auth-name" className="block text-xs font-medium text-slate-700">
                Full Name
              </label>
              <input
                id="auth-name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Maya Lin"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                required
              />
            </div>
          )}

          <div>
            <label htmlFor="auth-email" className="block text-xs font-medium text-slate-700">
              Email Address
            </label>
            <input
              id="auth-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="maya.lin@acme-exec.example"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              required
            />
          </div>

          <div>
            <label htmlFor="auth-password" className="block text-xs font-medium text-slate-700">
              Password
            </label>
            <input
              id="auth-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              required
            />
          </div>

          <button
            type="submit"
            disabled={submitting || offline}
            className="w-full rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {submitting
              ? 'Authenticating...'
              : mode === 'login'
              ? 'Sign In'
              : 'Create Account & Sign In'}
          </button>
        </form>
      </section>

      {demoInfo?.demo_accounts_enabled && demoInfo.demo_accounts.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <ShieldCheck className="h-4 w-4 text-emerald-600" />
            <span>Local Demo Personas (RBAC Verification)</span>
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            Executive and Chief of Staff roles can approve HITL queues and modify policies;
            Assistant role is read/draft-only for guarded actions.
          </p>
          <div className="mt-3 grid gap-2 sm:grid-cols-3">
            {demoInfo.demo_accounts.map((acc) => (
              <button
                key={acc.email}
                type="button"
                disabled={submitting}
                onClick={() => void handleDemoLogin(acc.email)}
                className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-left text-xs hover:border-indigo-300 hover:bg-indigo-50"
              >
                <p className="font-semibold text-slate-900">{acc.name}</p>
                <p className="text-[11px] uppercase text-indigo-700">{acc.role}</p>
                <p className="mt-0.5 truncate text-[10px] text-slate-500">{acc.email}</p>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
