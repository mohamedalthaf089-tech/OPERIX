import React, { useEffect, useState } from 'react';
import {
  BarChart3,
  Bell,
  Boxes,
  FileSpreadsheet,
  LayoutDashboard,
  LogOut,
  Menu,
  Radio,
  Settings,
  Truck,
  UserCheck,
  Users,
  X,
} from 'lucide-react';
import { apiRequest } from '../api';
import { COUNTRY_CURRENCIES, useCurrency } from '../currency';
import { useData } from '../hooks';
import { listenForUpdates } from '../liveUpdates';
import { User } from '../types';
import { AnalyticsReportsView } from './AnalyticsReportsView';
import { CrmView } from './CrmView';
import { EmployeesView } from './EmployeesView';
import { InventoryView } from './InventoryView';
import { NotificationsView } from './NotificationsView';
import { OverviewView } from './OverviewView';
import { SettingsView } from './SettingsView';
import { SupplyChainView } from './SupplyChainView';

interface DashboardShellProps {
  user: User;
  onUserUpdated: (user: User) => void;
  onLogout: () => void;
}

type NavTab =
  | 'overview'
  | 'inventory'
  | 'crm'
  | 'employees'
  | 'supply_chain'
  | 'analytics'
  | 'notifications'
  | 'reports'
  | 'settings';

export const DashboardShell: React.FC<DashboardShellProps> = ({ user, onUserUpdated, onLogout }) => {
  const { countryCode, setCountryCode } = useCurrency();
  const [activeTab, setActiveTab] = useState<NavTab>('overview');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [refreshTrigger, setRefreshTrigger] = useState(0);
  const [sseConnected, setSseConnected] = useState(false);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const bumpRefresh = () => setRefreshTrigger((n) => n + 1);

  const { data: notifications } = useData<{ unread_count: number }>('/api/notifications', refreshTrigger);
  const unreadCount = notifications?.unread_count ?? 0;

  useEffect(() => {
    let toastTimer: number | undefined;
    let stopped = false;

    // An administrator may have changed this person's role
    const refreshUser = async () => {
      try {
        const res = await apiRequest<{ user: User }>('/api/auth/me');
        if (!stopped) onUserUpdated(res.user);
      } catch {
        // Tried again at the next change or reconnect
      }
    };

    const stopListening = listenForUpdates({
      onStatus: setSseConnected,
      onMissedUpdates: () => {
        refreshUser();
        bumpRefresh();
      },
      onEvent: ({ type, payload }) => {
        if (type === 'notification_created' && payload?.title) {
          setToastMsg(`Live Alert: ${payload.title}`);
          window.clearTimeout(toastTimer);
          toastTimer = window.setTimeout(() => setToastMsg(null), 5000);
        }
        if (type === 'user_access_updated' && payload?.user_id === user.id) refreshUser();
        bumpRefresh();
      },
    });

    return () => {
      stopped = true;
      window.clearTimeout(toastTimer);
      stopListening();
    };
  }, [user.id]);

  const allNavItems: Array<{
    id: NavTab;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    roles: Array<User['role']>;
  }> = [
    { id: 'overview', label: 'Overview', icon: LayoutDashboard, roles: ['administrator', 'manager', 'staff'] },
    { id: 'inventory', label: 'Inventory', icon: Boxes, roles: ['administrator', 'manager', 'staff'] },
    { id: 'crm', label: 'Customers', icon: Users, roles: ['administrator', 'manager', 'staff'] },
    { id: 'employees', label: 'Employees', icon: UserCheck, roles: ['administrator', 'manager', 'staff'] },
    { id: 'supply_chain', label: 'Supply Chain', icon: Truck, roles: ['administrator', 'manager'] },
    { id: 'analytics', label: 'Analytics', icon: BarChart3, roles: ['administrator', 'manager'] },
    { id: 'notifications', label: 'Notifications', icon: Bell, roles: ['administrator', 'manager', 'staff'] },
    { id: 'reports', label: 'Reports', icon: FileSpreadsheet, roles: ['administrator', 'manager'] },
    { id: 'settings', label: 'Settings', icon: Settings, roles: ['administrator'] },
  ];

  const navItems = allNavItems.filter((item) => item.roles.includes(user.role));

  useEffect(() => {
    if (!navItems.some((item) => item.id === activeTab)) {
      setActiveTab('overview');
    }
  }, [user.role, activeTab]);

  return (
    <div className="relative h-dvh bg-black text-white flex overflow-hidden">
      {/* Same Full-Bleed Background Video (dimmed for data readability) */}
      <div className="fixed inset-0 bg-black z-0 pointer-events-none" aria-hidden="true">
        <video className="w-full h-full object-cover opacity-30" autoPlay muted loop playsInline>
          <source
            src="https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260809_012548_ef22562c-c0ae-4816-ad9d-f8922af4e6a7.mp4"
            type="video/mp4"
          />
        </video>
      </div>

      {/* Mobile Sidebar Backdrop */}
      {sidebarOpen && (
        <div
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-40 bg-black/70 backdrop-blur-sm lg:hidden"
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 border-r border-white/15 bg-black/85 backdrop-blur-xl flex flex-col transition-transform lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-white/10">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-full bg-white grid place-items-center shadow-[0_4px_14px_rgba(0,0,0,0.16)]">
              <img src="/assets/logo.webp" alt="" className="w-[72%] h-[72%] object-contain" />
            </div>
            <div className="leading-none">
              <div className="font-display text-xl text-white">OPERIX</div>
              <div className="text-[10px] text-[#8e8e8e] mt-0.5">Operations Console</div>
            </div>
          </div>
          <button onClick={() => setSidebarOpen(false)} className="lg:hidden text-[#c8c8c8]">
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1.5 p-3 overflow-y-auto">
          {navItems.map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setActiveTab(item.id);
                  setSidebarOpen(false);
                }}
                className={`w-full flex items-center justify-between rounded-full px-4 py-2.5 text-sm font-medium transition-all cursor-pointer ${
                  active
                    ? 'bg-white text-[#2e2e2e] font-semibold shadow-[0_4px_14px_rgba(0,0,0,0.16)]'
                    : 'text-[#c8c8c8] hover:bg-[#28282a] hover:text-white'
                }`}
              >
                <span className="flex items-center gap-3">
                  <item.icon className="h-4 w-4" />
                  {item.label}
                </span>
                {item.id === 'notifications' && unreadCount > 0 && (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                      active ? 'bg-black text-white' : 'bg-white text-black'
                    }`}
                  >
                    {unreadCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-white/10 p-4 space-y-3">
          <div className="rounded-2xl bg-[#28282a]/85 border border-white/15 p-3">
            <div className="text-xs font-semibold text-white truncate">{user.full_name}</div>
            <div className="text-[11px] text-[#a3a3a3] truncate">{user.business_name}</div>
            <span className="mt-2 inline-block rounded-full bg-white text-black px-2.5 py-0.5 text-[10px] font-semibold uppercase">
              {user.role}
            </span>
          </div>
          <button
            onClick={onLogout}
            className="w-full flex items-center justify-center gap-2 rounded-full bg-[#28282a] border border-white/15 py-2 text-xs font-medium text-[#c8c8c8] hover:bg-white hover:text-black transition-colors cursor-pointer"
          >
            <LogOut className="h-3.5 w-3.5" /> Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="relative z-10 flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 border-b border-white/10 bg-black/70 backdrop-blur-xl px-4 sm:px-6 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden rounded-full bg-[#28282a] p-2 text-white"
            >
              <Menu className="h-5 w-5" />
            </button>
            <h1 className="font-display text-xl sm:text-2xl text-white capitalize tracking-tight">
              {activeTab.replace('_', ' ')}
            </h1>
          </div>

          <div className="flex min-w-0 items-center gap-3">
            <select
              aria-label="Country and currency"
              value={countryCode}
              onChange={(e) => setCountryCode(e.target.value)}
              className="min-w-0 rounded-full border border-white/25 bg-[#28282a] px-3 py-1 text-xs font-medium text-white focus:border-white/60 focus:outline-none cursor-pointer"
            >
              {COUNTRY_CURRENCIES.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.country} ({c.currency})
                </option>
              ))}
            </select>

            <span
              className={`hidden sm:inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-medium border ${
                sseConnected
                  ? 'bg-[#28282a] border-white/35 text-white'
                  : 'bg-[#28282a] border-white/15 text-[#8e8e8e]'
              }`}
            >
              <Radio className={`h-3 w-3 ${sseConnected ? 'animate-pulse' : ''}`} />
              {sseConnected ? 'Live SSE Stream' : 'Connecting...'}
            </span>

            <button
              onClick={() => setActiveTab('notifications')}
              className="relative shrink-0 rounded-full border border-white/25 bg-[#28282a] p-2 text-white hover:bg-white hover:text-black transition-colors cursor-pointer"
              title="Notifications"
            >
              <Bell className="h-4 w-4" />
              {unreadCount > 0 && (
                <span className="absolute -top-1 -right-1 flex h-4 w-4 items-center justify-center rounded-full bg-white text-black text-[10px] font-bold">
                  {unreadCount}
                </span>
              )}
            </button>
          </div>
        </header>

        {toastMsg && (
          <div className="mx-4 sm:mx-6 mt-4 rounded-full border border-white/30 bg-[#28282a] px-4 py-2 text-xs font-medium text-white flex items-center justify-between">
            <span>{toastMsg}</span>
            <button onClick={() => setActiveTab('notifications')} className="underline text-white cursor-pointer">
              View Alert
            </button>
          </div>
        )}

        {/* Keyed by tab so each screen opens at the top instead of at the last screen's scroll position */}
        <main key={activeTab} className="flex-1 p-4 sm:p-6 lg:p-8 overflow-y-auto">
          {activeTab === 'overview' && (
            <OverviewView
              user={user}
              refreshTrigger={refreshTrigger}
              onNavigateModule={(t) => setActiveTab(t as NavTab)}
            />
          )}
          {activeTab === 'inventory' && (
            <InventoryView user={user} refreshTrigger={refreshTrigger} onDataChanged={bumpRefresh} />
          )}
          {activeTab === 'crm' && <CrmView refreshTrigger={refreshTrigger} onDataChanged={bumpRefresh} />}
          {activeTab === 'employees' && (
            <EmployeesView user={user} refreshTrigger={refreshTrigger} onDataChanged={bumpRefresh} />
          )}
          {activeTab === 'supply_chain' && (
            <SupplyChainView user={user} refreshTrigger={refreshTrigger} onDataChanged={bumpRefresh} />
          )}
          {activeTab === 'analytics' && (
            <AnalyticsReportsView mode="analytics" refreshTrigger={refreshTrigger} />
          )}
          {activeTab === 'notifications' && (
            <NotificationsView refreshTrigger={refreshTrigger} onDataChanged={bumpRefresh} />
          )}
          {activeTab === 'reports' && (
            <AnalyticsReportsView mode="reports" refreshTrigger={refreshTrigger} />
          )}
          {activeTab === 'settings' && <SettingsView user={user} onUserUpdated={onUserUpdated} />}
        </main>
      </div>
    </div>
  );
};
