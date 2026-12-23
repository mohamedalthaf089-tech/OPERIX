import React, { useState } from 'react';
import { AlertTriangle, Building, Edit, Plus, Truck } from 'lucide-react';
import { apiRequest } from '../api';
import { useCurrency } from '../currency';
import { localDate } from '../dates';
import { useData, useSaving } from '../hooks';
import { Order, Supplier, User } from '../types';
import { AmountField } from './AmountField';
import { ErrorMessage } from './ErrorMessage';

interface SupplyChainViewProps {
  user: User;
  refreshTrigger: number;
  onDataChanged: () => void;
}

const ORDER_STATUSES: Order['status'][] = [
  'placed',
  'processing',
  'dispatched',
  'in_transit',
  'delivered',
  'delayed',
];

const blankOrder = () => ({
  supplier_id: '',
  order_number: `PO-${new Date().getFullYear()}-${Math.floor(8900 + Math.random() * 900)}`,
  title: '',
  items_summary: '',
  total_amount: null as number | null,
  expected_delivery_date: localDate(5),
  carrier: 'Operix Freight',
  notes: '',
});

export const SupplyChainView: React.FC<SupplyChainViewProps> = ({ user, refreshTrigger, onDataChanged }) => {
  const { formatMoney } = useCurrency();
  const [statusFilter, setStatusFilter] = useState('All');
  const [showOrderModal, setShowOrderModal] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [newOrder, setNewOrder] = useState(blankOrder);
  const [newDate, setNewDate] = useState<{ orderId: number; date: string } | null>(null);
  const { saving, runSave } = useSaving();

  const canCreate = user.role === 'administrator' || user.role === 'manager';

  const orderList = useData<{ items: Order[] }>(
    `/api/supply-chain/orders?status_filter=${encodeURIComponent(statusFilter)}`,
    refreshTrigger
  );
  const supplierList = useData<{ items: Supplier[] }>('/api/supply-chain/suppliers', refreshTrigger);
  const orders = orderList.data?.items ?? [];
  const suppliers = supplierList.data?.items ?? [];

  const updateOrder = (orderId: number, change: Partial<Pick<Order, 'status' | 'expected_delivery_date'>>) =>
    runSave(async () => {
      setError(null);
      try {
        const { order } = await apiRequest<{ order: Order }>(`/api/supply-chain/orders/${orderId}/status`, {
          method: 'PATCH',
          body: JSON.stringify(change),
        });
        setNewDate(null);
        await orderList.reload();
        onDataChanged();
        if (change.status && order.status !== change.status) {
          setError(
            `${order.order_number} was due on ${order.expected_delivery_date}, so it stays marked as delayed. Give it a new delivery date first, then choose its status again.`
          );
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to update order');
      }
    });

  const handleCreateOrder = (e: React.FormEvent) => {
    e.preventDefault();
    return runSave(async () => {
      setFormError(null);
      try {
        await apiRequest('/api/supply-chain/orders', {
          method: 'POST',
          body: JSON.stringify({
            ...newOrder,
            supplier_id: newOrder.supplier_id ? Number(newOrder.supplier_id) : null,
          }),
        });
        setShowOrderModal(false);
        setNewOrder(blankOrder());
        await orderList.reload();
        onDataChanged();
      } catch (err) {
        setFormError(err instanceof Error ? err.message : 'Failed to create purchase order');
      }
    });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">Supply Chain & Shipment Tracking</h2>
          <p className="text-xs text-slate-400">Monitor supplier lead times, purchase orders, and automatic delay alerts.</p>
        </div>
        <div className="flex items-center gap-3">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-xs text-slate-200"
          >
            <option value="All">All Order Statuses</option>
            {ORDER_STATUSES.map((s) => (
              <option key={s} value={s}>{s.replace('_', ' ')}</option>
            ))}
          </select>
          {canCreate && (
            <button
              onClick={() => {
                setFormError(null);
                setShowOrderModal(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#2563EB] to-[#7C3AED] px-4 py-2 text-xs font-semibold text-white cursor-pointer"
            >
              <Plus className="h-4 w-4" /> New Purchase Order
            </button>
          )}
        </div>
      </div>

      <ErrorMessage message={error ?? orderList.error ?? supplierList.error} />

      {/* Supplier Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {suppliers.map((s) => (
          <div key={s.id} className="glass-card rounded-2xl p-4">
            <div className="flex items-center justify-between">
              <Building className="h-4 w-4 text-cyan-400" />
              <span className="rounded-full bg-blue-500/15 px-2 py-0.5 text-[10px] font-medium text-cyan-300 capitalize">
                {s.status.replace('_', ' ')}
              </span>
            </div>
            <div className="mt-2 font-semibold text-white text-sm">{s.name}</div>
            <div className="text-xs text-slate-400 mt-0.5">{s.country} · Lead: {s.lead_time_days}d · ★ {s.rating}</div>
          </div>
        ))}
      </div>

      {/* Orders Table */}
      <div className="glass-panel rounded-2xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-[#0B1228] text-xs uppercase text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-4 py-3">Order / Title</th>
                <th className="px-4 py-3">Supplier & Carrier</th>
                <th className="px-4 py-3">Expected Delivery</th>
                <th className="px-4 py-3">Amount</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {orders.map((o) => (
                <tr key={o.id} className="hover:bg-slate-800/30">
                  <td className="px-4 py-3">
                    <div className="font-semibold text-white flex items-center gap-1.5">
                      {o.status === 'delayed' && <AlertTriangle className="h-3.5 w-3.5 text-rose-400" />}
                      {o.order_number} — {o.title}
                    </div>
                    <div className="text-xs text-slate-400">{o.items_summary}</div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-300">
                    <div>{o.supplier_name || 'Direct'}</div>
                    <div className="text-slate-500 flex items-center gap-1 mt-0.5">
                      <Truck className="h-3 w-3" /> {o.carrier} ({o.tracking_code})
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-300">
                    {newDate?.orderId === o.id ? (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          updateOrder(o.id, { expected_delivery_date: newDate.date });
                        }}
                        className="flex items-center gap-1.5"
                      >
                        <input
                          type="date"
                          required
                          autoFocus
                          aria-label={`New delivery date for ${o.order_number}`}
                          value={newDate.date}
                          onChange={(e) => setNewDate({ orderId: o.id, date: e.target.value })}
                          className="rounded-lg bg-[#070B1A] border border-slate-700 px-2 py-1 text-xs text-white"
                        />
                        <button type="submit" disabled={saving} className="text-cyan-300 hover:underline cursor-pointer disabled:opacity-50">
                          Save
                        </button>
                        <button type="button" onClick={() => setNewDate(null)} className="text-slate-400 hover:underline cursor-pointer">
                          Cancel
                        </button>
                      </form>
                    ) : (
                      <span className="inline-flex items-center gap-1">
                        {o.expected_delivery_date}
                        {o.status !== 'delivered' && (
                          <button
                            onClick={() => setNewDate({ orderId: o.id, date: o.expected_delivery_date })}
                            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white cursor-pointer"
                            title="Change delivery date"
                          >
                            <Edit className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-slate-200">{formatMoney(o.total_amount, 0)}</td>
                  <td className="px-4 py-3">
                    <select
                      value={o.status}
                      disabled={saving}
                      onChange={(e) => updateOrder(o.id, { status: e.target.value as Order['status'] })}
                      className={`rounded-lg bg-[#070B1A] border px-2.5 py-1 text-xs capitalize disabled:opacity-50 ${
                        o.status === 'delayed'
                          ? 'border-rose-500/50 text-rose-300'
                          : o.status === 'delivered'
                          ? 'border-emerald-500/50 text-emerald-300'
                          : 'border-slate-700 text-cyan-300'
                      }`}
                    >
                      {ORDER_STATUSES.map((st) => (
                        <option key={st} value={st}>{st.replace('_', ' ')}</option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {showOrderModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="glass-panel w-full max-w-lg rounded-2xl p-6">
            <h3 className="text-lg font-bold text-white mb-4">Create Purchase Order</h3>
            <form onSubmit={handleCreateOrder} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <input
                  required
                  placeholder="Order Number"
                  value={newOrder.order_number}
                  onChange={(e) => setNewOrder({ ...newOrder, order_number: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
                <select
                  value={newOrder.supplier_id}
                  onChange={(e) => setNewOrder({ ...newOrder, supplier_id: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                >
                  <option value="">Select Supplier</option>
                  {suppliers.map((s) => (
                    <option key={s.id} value={s.id}>{s.name}</option>
                  ))}
                </select>
              </div>
              <input
                required
                placeholder="Order Title"
                value={newOrder.title}
                onChange={(e) => setNewOrder({ ...newOrder, title: e.target.value })}
                className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
              />
              <input
                required
                placeholder="Items Summary (e.g. 20x Servo Controllers)"
                value={newOrder.items_summary}
                onChange={(e) => setNewOrder({ ...newOrder, items_summary: e.target.value })}
                className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
              />
              <div className="grid grid-cols-3 gap-3">
                <AmountField
                  label="Amount"
                  usd={newOrder.total_amount}
                  onChange={(total_amount) => setNewOrder({ ...newOrder, total_amount })}
                />
                <label className="block text-[11px] text-slate-400">
                  Expected Delivery
                  <input
                    type="date"
                    required
                    value={newOrder.expected_delivery_date}
                    onChange={(e) => setNewOrder({ ...newOrder, expected_delivery_date: e.target.value })}
                    className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                  />
                </label>
                <label className="block text-[11px] text-slate-400">
                  Carrier
                  <input
                    required
                    value={newOrder.carrier}
                    onChange={(e) => setNewOrder({ ...newOrder, carrier: e.target.value })}
                    className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                  />
                </label>
              </div>
              <ErrorMessage message={formError} />
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowOrderModal(false)}
                  disabled={saving}
                  className="rounded-xl border border-slate-700 px-4 py-2 text-xs text-slate-300 cursor-pointer disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-xl bg-gradient-to-r from-[#2563EB] to-[#7C3AED] px-4 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
                >
                  Create Order
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
