import React, { useState } from 'react';
import { Bell, CheckCheck, CheckCircle2 } from 'lucide-react';
import { apiRequest } from '../api';
import { useData, useSaving } from '../hooks';
import { NotificationItem } from '../types';
import { ErrorMessage } from './ErrorMessage';

interface NotificationsViewProps {
  refreshTrigger: number;
  onDataChanged: () => void;
}

export const NotificationsView: React.FC<NotificationsViewProps> = ({ refreshTrigger, onDataChanged }) => {
  const [includeResolved, setIncludeResolved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { saving, runSave } = useSaving();
  const { data, error: loadError, reload } = useData<{ items: NotificationItem[] }>(
    `/api/notifications?include_resolved=${includeResolved}`,
    refreshTrigger
  );
  const items = data?.items ?? [];

  const update = (path: string, method: string) =>
    runSave(async () => {
      setError(null);
      try {
        await apiRequest(path, { method });
        await reload();
        onDataChanged();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to update notifications');
      }
    });

  const markRead = (id: number) => update(`/api/notifications/${id}/read`, 'PATCH');
  const markAllRead = () => update('/api/notifications/read-all', 'POST');

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">Real-Time Operational Notifications</h2>
          <p className="text-xs text-slate-400">
            Deduplicated alerts for low stock, delayed shipments, and overdue CRM follow-ups.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={includeResolved}
              onChange={(e) => setIncludeResolved(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900"
            />
            Show Resolved
          </label>
          <button
            onClick={markAllRead}
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-[#101A38] px-3.5 py-2 text-xs font-medium text-cyan-300 hover:border-cyan-400/50 cursor-pointer disabled:opacity-50"
          >
            <CheckCheck className="h-4 w-4" /> Mark All Read
          </button>
        </div>
      </div>

      <ErrorMessage message={error ?? loadError} />

      {!data ? null : items.length === 0 ? (
        <div className="glass-panel rounded-2xl p-12 text-center text-slate-400">
          <Bell className="mx-auto h-8 w-8 text-slate-600 mb-2" />
          No active operational alerts right now.
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((n) => (
            <div
              key={n.id}
              className={`glass-panel rounded-2xl p-4 flex flex-wrap items-center justify-between gap-4 ${
                n.is_read === 0 ? 'border-cyan-500/40' : 'opacity-80'
              }`}
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                      n.priority === 'critical'
                        ? 'bg-rose-500/20 text-rose-300'
                        : n.priority === 'high'
                        ? 'bg-amber-500/20 text-amber-300'
                        : 'bg-blue-500/20 text-cyan-300'
                    }`}
                  >
                    {n.priority}
                  </span>
                  <span className="text-[11px] uppercase tracking-wider text-slate-400">
                    {n.category.replace('_', ' ')}
                  </span>
                  {n.is_resolved === 1 && (
                    <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400">
                      <CheckCircle2 className="h-3 w-3" /> Resolved
                    </span>
                  )}
                </div>
                <h3 className="text-sm font-semibold text-white">{n.title}</h3>
                <p className="text-xs text-slate-300">{n.description}</p>
                <div className="text-[11px] text-slate-500">
                  {n.related_entity_type} #{n.related_entity_id} · {new Date(n.created_at).toLocaleString()}
                </div>
              </div>
              {n.is_read === 0 && (
                <button
                  onClick={() => markRead(n.id)}
                  disabled={saving}
                  className="rounded-xl border border-slate-700 px-3 py-1.5 text-xs text-cyan-300 hover:bg-slate-800 cursor-pointer disabled:opacity-50"
                >
                  Mark Read
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
