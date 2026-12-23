import React, { useState } from 'react';
import {
  AlertTriangle,
  Boxes,
  Clock,
  DollarSign,
  PackageX,
  RefreshCw,
  Search,
  Truck,
  UserCheck,
  Users,
  Database,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useCurrency } from '../currency';
import { useData } from '../hooks';
import { DashboardSummary, User } from '../types';
import { ErrorMessage } from './ErrorMessage';

interface OverviewViewProps {
  user: User;
  refreshTrigger: number;
  onNavigateModule: (tab: string) => void;
}

const PIE_COLORS = ['#06D6F5', '#2563EB', '#7C3AED', '#10B981', '#F59E0B', '#EF4444'];

export const OverviewView: React.FC<OverviewViewProps> = ({ user, refreshTrigger, onNavigateModule }) => {
  const { formatMoney, convertAmount, current } = useCurrency();
  const [category, setCategory] = useState('All');
  const [searchText, setSearchText] = useState('');
  const [search, setSearch] = useState('');
  const [days, setDays] = useState(14);

  const params = new URLSearchParams({ category, search, days: String(days) });
  const { data, error, loading, reload } = useData<DashboardSummary>(`/api/dashboard/summary?${params}`, refreshTrigger);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setSearch(searchText);
  };

  if (!data) {
    return error ? (
      <ErrorMessage message={error} />
    ) : (
      <div className="flex h-64 items-center justify-center text-slate-400">
        <RefreshCw className="mr-2 h-5 w-5 animate-spin text-cyan-400" /> Loading operational telemetry...
      </div>
    );
  }

  // The backend leaves out what staff may not see. Go by that, not by the role: it may have changed a moment ago.
  const { inventory_value } = data.kpis;
  const { customer_pipeline, order_status } = data.charts;
  const kpiCards = [
    { label: 'Total Products', value: data.kpis.total_products, icon: Boxes, grad: 'from-cyan-500/25 to-blue-600/25 text-cyan-300 border-cyan-400/25', tab: 'inventory' },
    { label: 'Inventory Value', value: inventory_value === undefined ? undefined : formatMoney(inventory_value, 2), icon: DollarSign, grad: 'from-emerald-500/25 to-teal-600/25 text-emerald-300 border-emerald-400/25', tab: 'inventory' },
    { label: 'Active Customers', value: data.kpis.active_customers, icon: Users, grad: 'from-blue-500/25 to-indigo-600/25 text-blue-300 border-blue-400/25', tab: 'crm' },
    { label: 'Total Employees', value: data.kpis.total_employees, icon: Users, grad: 'from-purple-500/25 to-fuchsia-600/25 text-purple-300 border-purple-400/25', tab: 'employees' },
    { label: 'Present Today', value: data.kpis.present_today, icon: UserCheck, grad: 'from-emerald-500/25 to-cyan-600/25 text-emerald-300 border-emerald-400/25', tab: 'employees' },
    { label: 'Pending Orders', value: data.kpis.pending_orders, icon: Truck, grad: 'from-sky-500/25 to-blue-600/25 text-sky-300 border-sky-400/25', tab: 'supply_chain' },
    { label: 'Delayed Shipments', value: data.kpis.delayed_shipments, icon: PackageX, grad: 'from-rose-500/25 to-orange-600/25 text-rose-300 border-rose-400/25', tab: 'supply_chain' },
    { label: 'Active Alerts', value: data.kpis.active_alerts, icon: AlertTriangle, grad: 'from-amber-500/25 to-rose-600/25 text-amber-300 border-amber-400/25', tab: 'notifications' },
  ].filter((k) => k.value !== undefined);

  return (
    <div className="space-y-6">
      <ErrorMessage message={error} />

      {/* Clear Quick-Action Guide for Easy Navigation */}
      <div className="glass-panel rounded-2xl p-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-lg text-white capitalize">
            {user.role} Operations Command
          </h2>
          <p className="text-xs text-[#a3a3a3]">
            {user.role === 'staff' && 'Daily floor tasks: record stock-in/out, log customer notes, and check in attendance.'}
            {user.role === 'manager' && 'Operations supervision: manage inventory, approve attendance, track orders, and export reports.'}
            {user.role === 'administrator' && 'Executive control: full access across all modules, analytics, and user governance.'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => onNavigateModule('inventory')}
            className="btn-white-pill px-3.5 py-1.5 text-xs cursor-pointer"
          >
            + Update Stock
          </button>
          <button
            onClick={() => onNavigateModule('crm')}
            className="rounded-full bg-[#28282a] border border-white/20 px-3.5 py-1.5 text-xs font-medium text-white hover:border-white/50 cursor-pointer"
          >
            CRM Follow-ups
          </button>
          <button
            onClick={() => onNavigateModule('employees')}
            className="rounded-full bg-[#28282a] border border-white/20 px-3.5 py-1.5 text-xs font-medium text-white hover:border-white/50 cursor-pointer"
          >
            Mark Attendance
          </button>
          {(user.role === 'administrator' || user.role === 'manager') && (
            <button
              onClick={() => onNavigateModule('supply_chain')}
              className="rounded-full bg-[#28282a] border border-white/20 px-3.5 py-1.5 text-xs font-medium text-white hover:border-white/50 cursor-pointer"
            >
              Track Orders
            </button>
          )}
          {user.role === 'administrator' && (
            <button
              onClick={() => onNavigateModule('settings')}
              className="rounded-full bg-[#28282a] border border-white/20 px-3.5 py-1.5 text-xs font-medium text-white hover:border-white/50 cursor-pointer"
            >
              User Roles
            </button>
          )}
        </div>
      </div>

      {/* Top Filter & Status Bar */}
      <div className="glass-panel rounded-2xl p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <form onSubmit={handleSearchSubmit} className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              placeholder="Filter SKU or product..."
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              className="rounded-xl bg-[#070B1A] border border-slate-700/80 pl-9 pr-3 py-1.5 text-sm text-white focus:border-cyan-400 focus:outline-none w-52"
            />
          </form>

          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="rounded-xl bg-[#070B1A] border border-slate-700/80 px-3 py-1.5 text-sm text-slate-200 focus:border-cyan-400 focus:outline-none"
          >
            <option value="All">All Categories</option>
            {data.categories.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>

          <select
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-xl bg-[#070B1A] border border-slate-700/80 px-3 py-1.5 text-sm text-slate-200 focus:border-cyan-400 focus:outline-none"
          >
            <option value={7}>Last 7 Days</option>
            <option value={14}>Last 14 Days</option>
            <option value={30}>Last 30 Days</option>
          </select>

          <button
            onClick={reload}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900/70 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-400/50 cursor-pointer"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-cyan-400' : ''}`} />
            Refresh
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 px-2.5 py-1 text-emerald-300">
            <Database className="h-3.5 w-3.5" /> {data.data_mode}
          </span>
          <span className="inline-flex items-center gap-1.5 text-slate-400">
            <Clock className="h-3.5 w-3.5" /> Updated {new Date(data.last_updated).toLocaleTimeString()}
          </span>
        </div>
      </div>

      {/* Role-Specific Summary KPI Cards */}
      <div className={`grid grid-cols-2 gap-4 ${kpiCards.length <= 4 ? 'sm:grid-cols-4' : 'sm:grid-cols-3 lg:grid-cols-4'}`}>
        {kpiCards.map((k) => (
          <button
            key={k.label}
            onClick={() => onNavigateModule(k.tab)}
            className="glass-card rounded-2xl p-4 text-left cursor-pointer group overflow-hidden"
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-400">{k.label}</span>
              <div className={`rounded-lg bg-gradient-to-br ${k.grad} border p-1.5 group-hover:scale-110 transition-transform`}>
                <k.icon className="h-4 w-4" />
              </div>
            </div>
            {/* Shrink long amounts to fit: the card hides anything wider, which cut off their last digits */}
            <div className="@container mt-2.5 text-2xl font-bold tracking-tight text-white">
              <span style={{ fontSize: `min(1em, ${175 / String(k.value).length}cqi)` }}>{k.value}</span>
            </div>
          </button>
        ))}
      </div>

      {/* 4 Charts Grid */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Inventory Movement Chart */}
        <div className="glass-panel rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-4">Inventory Movement (Units In vs Out)</h3>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.charts.inventory_movement}>
                <defs>
                  <linearGradient id="inGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#06D6F5" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#06D6F5" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="outGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#7C3AED" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#7C3AED" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="day" stroke="#64748B" fontSize={11} />
                <YAxis stroke="#64748B" fontSize={11} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#141418', borderColor: 'rgba(255,255,255,0.28)', borderRadius: 12, color: '#FFFFFF' }}
                  itemStyle={{ color: '#FFFFFF', fontWeight: 600 }}
                  labelStyle={{ color: '#06D6F5', fontWeight: 600 }}
                />
                <Area type="monotone" dataKey="stock_in" name="Stock In" stroke="#06D6F5" fill="url(#inGrad)" strokeWidth={2} />
                <Area type="monotone" dataKey="stock_out" name="Stock Out" stroke="#7C3AED" fill="url(#outGrad)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Employee Attendance Chart */}
        <div className="glass-panel rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-4">Employee Attendance Trend</h3>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.charts.employee_attendance}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="day" stroke="#64748B" fontSize={11} />
                <YAxis stroke="#64748B" fontSize={11} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#141418', borderColor: 'rgba(255,255,255,0.28)', borderRadius: 12, color: '#FFFFFF' }}
                  itemStyle={{ color: '#FFFFFF', fontWeight: 600 }}
                  labelStyle={{ color: '#06D6F5', fontWeight: 600 }}
                />
                <Bar dataKey="present" name="Present" stackId="a" fill="#10B981" radius={[0, 0, 0, 0]} />
                <Bar dataKey="late" name="Late" stackId="a" fill="#F59E0B" />
                <Bar dataKey="half_day" name="Half Day" stackId="a" fill="#38BDF8" />
                <Bar dataKey="absent" name="Absent" stackId="a" fill="#EF4444" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Customer Pipeline Chart (Administrator & Manager) */}
        {customer_pipeline && (
          <div className="glass-panel rounded-2xl p-5">
            <h3 className="text-sm font-semibold text-white mb-4">Customer Pipeline Distribution</h3>
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={customer_pipeline.map((p) => ({ ...p, value: Math.round(convertAmount(p.value)) }))}
                  layout="vertical"
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis type="number" stroke="#64748B" fontSize={11} />
                  <YAxis dataKey="status" type="category" stroke="#94A3B8" fontSize={11} width={75} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#141418', borderColor: 'rgba(255,255,255,0.28)', borderRadius: 12, color: '#FFFFFF' }}
                    itemStyle={{ color: '#FFFFFF', fontWeight: 600 }}
                    labelStyle={{ color: '#06D6F5', fontWeight: 600 }}
                  />
                  <Bar dataKey="value" name={`Pipeline Value (${current.currency})`} fill="#2563EB" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}

        {/* Order Status Chart (Administrator & Manager) */}
        {order_status && (
          <div className="glass-panel rounded-2xl p-5">
            <h3 className="text-sm font-semibold text-white mb-4">Supply Chain Order Status</h3>
            <div className="h-60 flex items-center">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={order_status}
                    dataKey="count"
                    nameKey="status"
                    cx="50%"
                    cy="50%"
                    innerRadius={52}
                    outerRadius={82}
                    paddingAngle={4}
                  >
                    {order_status.map((_, idx) => (
                      <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                  contentStyle={{ backgroundColor: '#141418', borderColor: 'rgba(255,255,255,0.28)', borderRadius: 12, color: '#FFFFFF' }}
                  itemStyle={{ color: '#FFFFFF', fontWeight: 600 }}
                  labelStyle={{ color: '#06D6F5', fontWeight: 600 }}
                />
                </PieChart>
              </ResponsiveContainer>
              <div className="space-y-1.5 pr-4 text-xs">
                {order_status.map((item, idx) => (
                  <div key={item.status} className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }} />
                    <span className="capitalize text-slate-300">{item.status.replace('_', ' ')}:</span>
                    <span className="font-semibold text-white">{item.count}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Bottom Operational Panels */}
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Low-Stock Alerts */}
        <div className="glass-panel rounded-2xl p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-white">Low-Stock Alerts</h3>
            <button onClick={() => onNavigateModule('inventory')} className="text-xs text-cyan-400 hover:underline cursor-pointer">
              Manage
            </button>
          </div>
          {data.low_stock_alerts.length === 0 ? (
            <p className="text-xs text-slate-400 py-6 text-center">All products are above reorder thresholds.</p>
          ) : (
            <div className="space-y-2.5">
              {data.low_stock_alerts.map((item) => (
                <div key={item.id} className="rounded-xl bg-[#070B1A]/80 border border-rose-500/25 p-3 flex items-center justify-between">
                  <div>
                    <div className="text-xs font-semibold text-white">{item.name}</div>
                    <div className="text-[11px] text-slate-400">{item.sku} · {item.category}</div>
                  </div>
                  <div className="text-right">
                    <div className="text-xs font-bold text-rose-400">{item.quantity} {item.unit}</div>
                    <div className="text-[10px] text-slate-500">Min: {item.reorder_threshold}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Pending Follow-Up Reminders */}
        <div className="glass-panel rounded-2xl p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-white">Overdue CRM Follow-Ups</h3>
            <button onClick={() => onNavigateModule('crm')} className="text-xs text-cyan-400 hover:underline cursor-pointer">
              Open CRM
            </button>
          </div>
          {data.overdue_followups.length === 0 ? (
            <p className="text-xs text-slate-400 py-6 text-center">No overdue customer follow-ups.</p>
          ) : (
            <div className="space-y-2.5">
              {data.overdue_followups.map((c) => (
                <div key={c.id} className="rounded-xl bg-[#070B1A]/80 border border-amber-500/25 p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-white">{c.company_name}</span>
                    <span className="text-[11px] text-amber-400">Due {c.follow_up_date}</span>
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">{c.contact_name} · {c.enquiry_topic}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Recent Activity Timeline */}
        <div className="glass-panel rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3">Recent Activity Timeline</h3>
          <div className="space-y-3 max-h-64 overflow-y-auto pr-1">
            {data.recent_activity.map((act) => (
              <div key={act.id} className="border-l-2 border-cyan-500/40 pl-3 py-0.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-cyan-300">{act.action}</span>
                  {act.is_simulated === 1 && (
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[9px] text-slate-400">Demo Baseline</span>
                  )}
                </div>
                <p className="text-xs text-slate-300 mt-0.5">{act.details}</p>
                <span className="text-[10px] text-slate-500">
                  {act.actor_name} · {new Date(act.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
