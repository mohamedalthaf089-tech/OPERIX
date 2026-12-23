import { useEffect, useState } from 'react';
import { ApiError, apiRequest, getStoredToken, onSessionEnded, setStoredToken } from './api';
import { AuthView } from './components/AuthView';
import { DashboardShell } from './components/DashboardShell';
import { LandingPage } from './components/LandingPage';
import { CurrencyProvider } from './currency';
import { User } from './types';

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState<'landing' | 'auth' | 'dashboard'>('landing');
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [checkingSession, setCheckingSession] = useState(true);
  const [backendIsDown, setBackendIsDown] = useState(false);
  const [signInMessage, setSignInMessage] = useState<string | null>(null);

  useEffect(() => {
    onSessionEnded((message) => {
      setUser(null);
      setSignInMessage(message);
      setAuthMode('login');
      setView('auth');
    });

    if (!getStoredToken()) {
      setCheckingSession(false);
      return;
    }
    let stopped = false;
    let retryTimer: number | undefined;
    const checkSession = async () => {
      try {
        const res = await apiRequest<{ user: User }>('/api/auth/me');
        if (stopped) return;
        setUser(res.user);
        setView('dashboard');
      } catch (err) {
        if (stopped) return;
        // Only the backend can say that a session is over. No answer means trying again, not signing out.
        if (!(err instanceof ApiError && err.status === 401)) {
          setBackendIsDown(true);
          retryTimer = window.setTimeout(checkSession, 3000);
          return;
        }
      }
      setCheckingSession(false);
    };
    checkSession();
    return () => {
      stopped = true;
      window.clearTimeout(retryTimer);
    };
  }, []);

  if (checkingSession) {
    return (
      <div className="min-h-screen bg-[#070B1A] flex items-center justify-center text-slate-400 text-sm">
        {backendIsDown ? "Can't reach the OPERIX server. Trying again..." : 'Initializing OPERIX Command Center...'}
      </div>
    );
  }

  if (view === 'dashboard' && user) {
    return (
      <CurrencyProvider>
        <DashboardShell
          user={user}
          onUserUpdated={setUser}
          onLogout={() => {
            setStoredToken(null);
            setUser(null);
            setView('landing');
          }}
        />
      </CurrencyProvider>
    );
  }

  if (view === 'auth') {
    return (
      <AuthView
        initialMode={authMode}
        initialMessage={signInMessage}
        onSuccess={(u) => {
          setUser(u);
          setView('dashboard');
        }}
        onBackToLanding={() => setView('landing')}
      />
    );
  }

  return (
    <LandingPage
      onNavigateAuth={(mode) => {
        setSignInMessage(null);
        setAuthMode(mode);
        setView('auth');
      }}
    />
  );
}

export default App;
