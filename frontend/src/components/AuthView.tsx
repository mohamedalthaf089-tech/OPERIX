import React, { useState } from 'react';
import { ArrowLeft, KeyRound, Lock, Mail, ShieldCheck, User as UserIcon, Building2, Loader2 } from 'lucide-react';
import { publicRequest, setStoredToken } from '../api';
import { User, UserRole } from '../types';

interface AuthViewProps {
  initialMode?: 'login' | 'register';
  initialMessage?: string | null;
  onSuccess: (user: User) => void;
  onBackToLanding: () => void;
}

type AuthMode = 'login' | 'register' | 'forgot' | 'reset';

export const AuthView: React.FC<AuthViewProps> = ({
  initialMode = 'login',
  initialMessage = null,
  onSuccess,
  onBackToLanding,
}) => {
  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [email, setEmail] = useState('manager@operix.io');
  const [password, setPassword] = useState('OperixManager!2026');
  const [fullName, setFullName] = useState('');
  const [department, setDepartment] = useState('Operations');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(initialMessage);

  const switchMode = (next: AuthMode) => {
    setMode(next);
    setError(null);
    setInfo(null);
    // The sign-in form starts out filled with a demo account. Its public password must not end up on a new one.
    setPassword('');
    if (next === 'register') setEmail('');
  };

  const fillDemo = (demoRole: UserRole) => {
    setError(null);
    setInfo(null);
    if (demoRole === 'administrator') {
      setEmail('admin@operix.io');
      setPassword('OperixAdmin!2026');
    } else if (demoRole === 'manager') {
      setEmail('manager@operix.io');
      setPassword('OperixManager!2026');
    } else {
      setEmail('staff@operix.io');
      setPassword('OperixStaff!2026');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      if (mode === 'login') {
        const res = await publicRequest<{ access_token: string; user: User }>('/api/auth/login', {
          method: 'POST',
          body: JSON.stringify({ email, password }),
        });
        setStoredToken(res.access_token);
        onSuccess(res.user);
      } else if (mode === 'register') {
        const res = await publicRequest<{ message: string }>('/api/auth/register', {
          method: 'POST',
          body: JSON.stringify({ email, password, full_name: fullName, department }),
        });
        switchMode('login');
        setInfo(res.message);
      } else if (mode === 'forgot') {
        const res = await publicRequest<{ message: string }>('/api/auth/forgot-password', {
          method: 'POST',
          body: JSON.stringify({ email }),
        });
        setResetToken('');
        setNewPassword('');
        switchMode('reset');
        setInfo(res.message);
      } else if (mode === 'reset') {
        const res = await publicRequest<{ message: string }>('/api/auth/reset-password', {
          method: 'POST',
          body: JSON.stringify({ token: resetToken, new_password: newPassword }),
        });
        switchMode('login');
        setInfo(res.message);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication error');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="relative min-h-screen bg-black text-white flex flex-col justify-center items-center px-4 py-12 overflow-hidden">
      {/* Same Full-Bleed Background Video */}
      <div className="fixed inset-0 bg-black z-0 pointer-events-none" aria-hidden="true">
        <video className="w-full h-full object-cover opacity-55" autoPlay muted loop playsInline>
          <source
            src="https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260809_012548_ef22562c-c0ae-4816-ad9d-f8922af4e6a7.mp4"
            type="video/mp4"
          />
        </video>
      </div>

      <div className="relative z-10 w-full max-w-md">
        <button
          onClick={onBackToLanding}
          className="mb-5 inline-flex items-center gap-2 rounded-full bg-[#28282a] border border-white/25 px-4 py-1.5 text-xs font-medium text-[#c4c2c3] hover:text-white hover:border-white/50 transition-all cursor-pointer"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Home
        </button>

        <div className="glass-panel rounded-3xl p-8">
          <div className="mb-6 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="h-11 w-11 rounded-full bg-white grid place-items-center shadow-[0_4px_14px_rgba(0,0,0,0.16)]">
                <img src="/assets/logo.webp" alt="" className="w-[72%] h-[72%] object-contain" />
              </div>
              <span className="font-display text-2xl text-white tracking-tight">OPERIX</span>
            </div>
            <span className="rounded-full bg-[#28282a] border border-white/30 px-3 py-1 text-[11px] font-medium text-[#c4c2c3]">
              RBAC Secured
            </span>
          </div>

          <h1 className="font-display text-3xl text-white tracking-tight">
            {mode === 'login' && 'Sign In'}
            {mode === 'register' && 'Create Account'}
            {mode === 'forgot' && 'Recover Access'}
            {mode === 'reset' && 'Reset Password'}
          </h1>
          <p className="mt-1.5 text-sm text-[#a3a3a3]">
            {mode === 'login' && 'Access real-time inventory, CRM, workforce, and supply chain intelligence.'}
            {mode === 'register' && 'Ask for an account. An administrator sets your role and allows access.'}
            {mode === 'forgot' && 'Enter your email to create a password reset code.'}
            {mode === 'reset' && 'Enter your reset code and choose a new password.'}
          </p>

          {mode === 'login' && (
            <div className="mt-5 rounded-2xl bg-black/55 border border-white/15 p-3.5 space-y-2.5">
              <div className="text-[11px] font-medium uppercase tracking-wider text-[#8e8e8e]">
                Quick-Fill Demo Account (Click a Role)
              </div>
              <div className="grid grid-cols-3 gap-2">
                {(['administrator', 'manager', 'staff'] as UserRole[]).map((r) => {
                  const selected = email.startsWith(r === 'administrator' ? 'admin' : r);
                  return (
                    <button
                      key={r}
                      type="button"
                      onClick={() => fillDemo(r)}
                      className={`rounded-full px-2.5 py-1.5 text-xs font-medium capitalize transition-all cursor-pointer ${
                        selected
                          ? 'bg-white text-black font-semibold'
                          : 'bg-[#28282a] text-[#c8c8c8] border border-white/15 hover:text-white'
                      }`}
                    >
                      {r}
                    </button>
                  );
                })}
              </div>
              <div className="text-[11px] text-[#a3a3a3] leading-relaxed">
                {email.startsWith('admin') && 'Administrator: Full access to all modules, product deletion & user roles.'}
                {email.startsWith('manager') && 'Manager: Add/edit inventory, correct attendance, manage orders & reports.'}
                {email.startsWith('staff') && 'Staff: Record stock-in/out, log CRM notes & daily attendance check-in.'}
              </div>
            </div>
          )}

          {error && (
            <div className="mt-4 rounded-2xl border border-rose-400/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
              {error}
            </div>
          )}
          {info && (
            <div className="mt-4 rounded-2xl border border-white/30 bg-white/10 px-4 py-3 text-sm text-white">
              {info}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            {mode === 'register' && (
              <>
                <div>
                  <label className="block text-xs font-medium text-[#c4c2c3] mb-1.5">Full Name</label>
                  <div className="relative">
                    <UserIcon className="absolute left-3.5 top-2.5 h-4 w-4 text-[#8e8e8e]" />
                    <input
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Alex Rivera"
                      className="w-full rounded-xl bg-black/60 border border-white/15 pl-10 pr-3 py-2 text-sm text-white focus:border-white/60 focus:outline-none"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#c4c2c3] mb-1.5">Department</label>
                  <div className="relative">
                    <Building2 className="absolute left-3.5 top-2.5 h-4 w-4 text-[#8e8e8e]" />
                    <input
                      type="text"
                      required
                      value={department}
                      onChange={(e) => setDepartment(e.target.value)}
                      className="w-full rounded-xl bg-black/60 border border-white/15 pl-10 pr-3 py-2 text-sm text-white focus:border-white/60 focus:outline-none"
                    />
                  </div>
                </div>
              </>
            )}

            {(mode === 'login' || mode === 'register' || mode === 'forgot') && (
              <div>
                <label className="block text-xs font-medium text-[#c4c2c3] mb-1.5">Work Email</label>
                <div className="relative">
                  <Mail className="absolute left-3.5 top-2.5 h-4 w-4 text-[#8e8e8e]" />
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@company.com"
                    className="w-full rounded-xl bg-black/60 border border-white/15 pl-10 pr-3 py-2 text-sm text-white focus:border-white/60 focus:outline-none"
                  />
                </div>
              </div>
            )}

            {(mode === 'login' || mode === 'register') && (
              <div>
                <label className="block text-xs font-medium text-[#c4c2c3] mb-1.5">Password</label>
                <div className="relative">
                  <Lock className="absolute left-3.5 top-2.5 h-4 w-4 text-[#8e8e8e]" />
                  <input
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="w-full rounded-xl bg-black/60 border border-white/15 pl-10 pr-3 py-2 text-sm text-white focus:border-white/60 focus:outline-none"
                  />
                </div>
              </div>
            )}

            {mode === 'reset' && (
              <>
                <div>
                  <label className="block text-xs font-medium text-[#c4c2c3] mb-1.5">Reset Code</label>
                  <div className="relative">
                    <KeyRound className="absolute left-3.5 top-2.5 h-4 w-4 text-[#8e8e8e]" />
                    <input
                      type="text"
                      required
                      value={resetToken}
                      onChange={(e) => setResetToken(e.target.value)}
                      className="w-full rounded-xl bg-black/60 border border-white/15 pl-10 pr-3 py-2 text-sm text-white focus:border-white/60 focus:outline-none"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#c4c2c3] mb-1.5">New Password</label>
                  <div className="relative">
                    <Lock className="absolute left-3.5 top-2.5 h-4 w-4 text-[#8e8e8e]" />
                    <input
                      type="password"
                      required
                      minLength={6}
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      className="w-full rounded-xl bg-black/60 border border-white/15 pl-10 pr-3 py-2 text-sm text-white focus:border-white/60 focus:outline-none"
                    />
                  </div>
                </div>
              </>
            )}

            <button
              type="submit"
              disabled={loading}
              className="btn-white-pill w-full flex items-center justify-center gap-2 py-2.5 text-sm disabled:opacity-50 cursor-pointer"
            >
              {loading && <Loader2 className="h-4 w-4 animate-spin" />}
              {mode === 'login' && 'Sign in'}
              {mode === 'register' && 'Get Started'}
              {mode === 'forgot' && 'Create Reset Code'}
              {mode === 'reset' && 'Update Password'}
            </button>
          </form>

          <div className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-4 text-xs text-[#8e8e8e]">
            {mode === 'login' ? (
              <>
                <button onClick={() => switchMode('forgot')} className="hover:text-white cursor-pointer">
                  Forgot password?
                </button>
                <button onClick={() => switchMode('register')} className="text-white hover:underline cursor-pointer">
                  Create new account
                </button>
              </>
            ) : (
              <button onClick={() => switchMode('login')} className="text-white hover:underline cursor-pointer">
                Back to sign in
              </button>
            )}
          </div>

          <div className="mt-4 flex items-center gap-2 text-[11px] text-[#8e8e8e]">
            <ShieldCheck className="h-4 w-4 text-white shrink-0" />
            <span>Role-based access enforced server-side for Administrator, Manager, and Staff.</span>
          </div>
        </div>
      </div>
    </div>
  );
};
