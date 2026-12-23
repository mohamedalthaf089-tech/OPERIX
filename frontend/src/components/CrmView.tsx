import React, { useState } from 'react';
import { CalendarClock, MessageSquarePlus, Plus, Search, UserPlus } from 'lucide-react';
import { apiRequest } from '../api';
import { useCurrency } from '../currency';
import { localDate } from '../dates';
import { useData, useSaving } from '../hooks';
import { Customer, CustomerInteraction } from '../types';
import { AmountField } from './AmountField';
import { ErrorMessage } from './ErrorMessage';

interface CrmViewProps {
  refreshTrigger: number;
  onDataChanged: () => void;
}

const blankCustomer = () => ({
  company_name: '',
  contact_name: '',
  email: '',
  phone: '',
  status: 'lead' as Customer['status'],
  enquiry_topic: '',
  follow_up_date: localDate(),
  estimated_value: null as number | null,
  notes: '',
});

const blankInteraction = { interaction_type: 'call', summary: '', outcome: '', next_follow_up_date: '' };

interface CustomerPanelProps {
  customer: Customer;
  refreshTrigger: number;
  onSaved: (customer: Customer) => void;
  onClose: () => void;
}

/** Give it the customer's id as key, so that nothing typed or loaded for one customer shows up at another. */
const CustomerPanel: React.FC<CustomerPanelProps> = ({ customer, refreshTrigger, onSaved, onClose }) => {
  const [newInteraction, setNewInteraction] = useState(blankInteraction);
  const [error, setError] = useState<string | null>(null);
  const { saving, runSave } = useSaving();
  const address = `/api/crm/customers/${customer.id}/interactions`;
  const history = useData<{ items: CustomerInteraction[] }>(address, refreshTrigger);

  const handleLogInteraction = (e: React.FormEvent) => {
    e.preventDefault();
    return runSave(async () => {
      setError(null);
      try {
        const res = await apiRequest<{ customer: Customer }>(address, {
          method: 'POST',
          body: JSON.stringify({ ...newInteraction, next_follow_up_date: newInteraction.next_follow_up_date || null }),
        });
        setNewInteraction(blankInteraction);
        await history.reload();
        onSaved(res.customer);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to log interaction');
      }
    });
  };

  return (
    <div className="lg:col-span-5 glass-panel rounded-2xl p-5 space-y-4">
      <div className="flex items-start justify-between">
        <div>
          <h3 className="text-lg font-bold text-white">{customer.company_name}</h3>
          <p className="text-xs text-slate-400">
            {customer.contact_name} · {customer.phone}
          </p>
        </div>
        <button
          onClick={onClose}
          className="text-xs text-slate-400 hover:text-white cursor-pointer"
        >
          Close
        </button>
      </div>
      <div className="rounded-xl bg-[#070B1A]/80 border border-slate-800 p-3 text-xs text-slate-300">
        <div className="font-semibold text-cyan-300 mb-1">Notes & Reminders</div>
        {customer.notes || 'No notes recorded.'}
      </div>

      <form onSubmit={handleLogInteraction} className="space-y-2.5 border-t border-slate-800 pt-3">
        <div className="text-xs font-semibold text-white flex items-center gap-1.5">
          <MessageSquarePlus className="h-4 w-4 text-cyan-400" /> Log Interaction
        </div>
        <div className="grid grid-cols-2 gap-2">
          <select
            value={newInteraction.interaction_type}
            onChange={(e) => setNewInteraction({ ...newInteraction, interaction_type: e.target.value })}
            className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-1.5 text-xs text-white"
          >
            <option value="call">Call</option>
            <option value="email">Email</option>
            <option value="meeting">Meeting</option>
            <option value="follow_up">Follow-Up</option>
          </select>
          <input
            placeholder="Outcome"
            value={newInteraction.outcome}
            onChange={(e) => setNewInteraction({ ...newInteraction, outcome: e.target.value })}
            className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-1.5 text-xs text-white"
          />
        </div>
        <input
          required
          placeholder="Interaction summary..."
          value={newInteraction.summary}
          onChange={(e) => setNewInteraction({ ...newInteraction, summary: e.target.value })}
          className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-1.5 text-xs text-white"
        />
        <label className="block text-[11px] text-slate-400">
          Next follow-up (leave empty to keep {customer.follow_up_date})
          <input
            type="date"
            min={localDate()}
            value={newInteraction.next_follow_up_date}
            onChange={(e) => setNewInteraction({ ...newInteraction, next_follow_up_date: e.target.value })}
            className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-1.5 text-xs text-white"
          />
        </label>
        <ErrorMessage message={error ?? history.error} />
        <button
          type="submit"
          disabled={saving}
          className="w-full rounded-xl bg-blue-600 py-1.5 text-xs font-semibold text-white hover:bg-blue-500 cursor-pointer disabled:opacity-50"
        >
          Save Interaction
        </button>
      </form>

      <div className="space-y-2 max-h-56 overflow-y-auto pt-2">
        {history.data?.items.map((i) => (
          <div key={i.id} className="rounded-xl bg-[#070B1A]/70 border border-slate-800/80 p-3 text-xs">
            <div className="flex justify-between text-cyan-300 font-semibold capitalize">
              <span>{i.interaction_type}</span>
              <span className="text-[10px] text-slate-500">{new Date(i.created_at).toLocaleDateString()}</span>
            </div>
            <p className="text-slate-200 mt-1">{i.summary}</p>
            {i.outcome && <p className="text-slate-400 mt-0.5">Outcome: {i.outcome}</p>}
          </div>
        ))}
      </div>
    </div>
  );
};

export const CrmView: React.FC<CrmViewProps> = ({ refreshTrigger, onDataChanged }) => {
  const { formatMoney } = useCurrency();
  const [searchText, setSearchText] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [selectedCustomer, setSelectedCustomer] = useState<Customer | null>(null);
  const [showAddModal, setShowAddModal] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const [newCustomer, setNewCustomer] = useState(blankCustomer);
  const { saving, runSave } = useSaving();

  const params = new URLSearchParams({ search, status_filter: statusFilter, overdue_only: String(overdueOnly) });
  const { data, error: loadError, reload } = useData<{ items: Customer[] }>(`/api/crm/customers?${params}`, refreshTrigger);
  const customers = data?.items ?? [];
  // As listed now, or as last seen when a filter has taken the open customer off the list
  const selected = customers.find((c) => c.id === selectedCustomer?.id) ?? selectedCustomer;

  const handleCreateCustomer = (e: React.FormEvent) => {
    e.preventDefault();
    return runSave(async () => {
      setFormError(null);
      try {
        await apiRequest('/api/crm/customers', {
          method: 'POST',
          body: JSON.stringify(newCustomer),
        });
        setShowAddModal(false);
        setNewCustomer(blankCustomer());
        await reload();
        onDataChanged();
      } catch (err) {
        setFormError(err instanceof Error ? err.message : 'Failed to create customer');
      }
    });
  };

  const handleStatusChange = (c: Customer, status: Customer['status']) =>
    runSave(async () => {
      setError(null);
      try {
        await apiRequest(`/api/crm/customers/${c.id}`, {
          method: 'PUT',
          body: JSON.stringify({ status }),
        });
        await reload();
        onDataChanged();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to update status');
      }
    });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">Customer Relationship Management</h2>
          <p className="text-xs text-slate-400">Track leads, enquiries, follow-up schedules, and interaction history.</p>
        </div>
        <button
          onClick={() => {
            setFormError(null);
            setShowAddModal(true);
          }}
          className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#2563EB] to-[#7C3AED] px-4 py-2 text-xs font-semibold text-white cursor-pointer"
        >
          <UserPlus className="h-4 w-4" /> Add Customer
        </button>
      </div>

      <ErrorMessage message={error ?? loadError} />

      <div className="glass-panel rounded-2xl p-4 flex flex-wrap items-center gap-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(searchText);
          }}
          className="relative flex-1 min-w-[220px]"
        >
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            placeholder="Search company, contact, or enquiry..."
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            className="w-full rounded-xl bg-[#070B1A] border border-slate-700/80 pl-9 pr-3 py-1.5 text-sm text-white"
          />
        </form>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl bg-[#070B1A] border border-slate-700/80 px-3 py-1.5 text-sm text-slate-200"
        >
          <option value="All">All Statuses</option>
          <option value="lead">Lead</option>
          <option value="prospect">Prospect</option>
          <option value="active">Active</option>
          <option value="at_risk">At Risk</option>
          <option value="inactive">Inactive</option>
        </select>
        <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            checked={overdueOnly}
            onChange={(e) => setOverdueOnly(e.target.checked)}
            className="rounded border-slate-600 bg-slate-900"
          />
          Overdue Follow-Ups Only
        </label>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className={`${selected ? 'lg:col-span-7' : 'lg:col-span-12'} glass-panel rounded-2xl overflow-hidden`}>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-[#0B1228] text-xs uppercase text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="px-4 py-3">Company / Contact</th>
                  <th className="px-4 py-3">Enquiry</th>
                  <th className="px-4 py-3">Follow-Up</th>
                  <th className="px-4 py-3">Value</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {customers.map((c) => (
                  <tr
                    key={c.id}
                    onClick={() => setSelectedCustomer(c)}
                    className={`cursor-pointer hover:bg-slate-800/35 transition-colors ${
                      selected?.id === c.id ? 'bg-blue-600/10' : ''
                    }`}
                  >
                    <td className="px-4 py-3">
                      <div className="font-semibold text-white">{c.company_name}</div>
                      <div className="text-xs text-slate-400">{c.contact_name} · {c.email}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-300 max-w-xs">{c.enquiry_topic}</td>
                    <td className="px-4 py-3 text-xs">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 ${
                          c.is_overdue ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30' : 'text-slate-300'
                        }`}
                      >
                        <CalendarClock className="h-3 w-3" /> {c.follow_up_date}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-slate-200">{formatMoney(c.estimated_value, 0)}</td>
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <select
                        value={c.status}
                        disabled={saving}
                        onChange={(e) => handleStatusChange(c, e.target.value as Customer['status'])}
                        className="rounded-lg bg-[#070B1A] border border-slate-700 px-2 py-1 text-xs text-cyan-300 capitalize disabled:opacity-50"
                      >
                        <option value="lead">lead</option>
                        <option value="prospect">prospect</option>
                        <option value="active">active</option>
                        <option value="at_risk">at_risk</option>
                        <option value="inactive">inactive</option>
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {selected && (
          <CustomerPanel
            key={selected.id}
            customer={selected}
            refreshTrigger={refreshTrigger}
            onSaved={(customer) => {
              setSelectedCustomer(customer);
              onDataChanged();
            }}
            onClose={() => setSelectedCustomer(null)}
          />
        )}
      </div>

      {showAddModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="glass-panel w-full max-w-lg rounded-2xl p-6">
            <h3 className="text-lg font-bold text-white mb-4">Add Customer / Lead</h3>
            <form onSubmit={handleCreateCustomer} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <input
                  required
                  placeholder="Company Name"
                  value={newCustomer.company_name}
                  onChange={(e) => setNewCustomer({ ...newCustomer, company_name: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
                <input
                  required
                  placeholder="Contact Name"
                  value={newCustomer.contact_name}
                  onChange={(e) => setNewCustomer({ ...newCustomer, contact_name: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input
                  type="email"
                  required
                  placeholder="Email"
                  value={newCustomer.email}
                  onChange={(e) => setNewCustomer({ ...newCustomer, email: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
                <input
                  required
                  placeholder="Phone"
                  value={newCustomer.phone}
                  onChange={(e) => setNewCustomer({ ...newCustomer, phone: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
              </div>
              <input
                required
                placeholder="Enquiry Topic"
                value={newCustomer.enquiry_topic}
                onChange={(e) => setNewCustomer({ ...newCustomer, enquiry_topic: e.target.value })}
                className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
              />
              <div className="grid grid-cols-3 gap-3">
                <label className="block text-[11px] text-slate-400">
                  Status
                  <select
                    value={newCustomer.status}
                    onChange={(e) => setNewCustomer({ ...newCustomer, status: e.target.value as Customer['status'] })}
                    className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                  >
                    <option value="lead">Lead</option>
                    <option value="prospect">Prospect</option>
                    <option value="active">Active</option>
                  </select>
                </label>
                <label className="block text-[11px] text-slate-400">
                  Follow-Up Date
                  <input
                    type="date"
                    required
                    value={newCustomer.follow_up_date}
                    onChange={(e) => setNewCustomer({ ...newCustomer, follow_up_date: e.target.value })}
                    className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                  />
                </label>
                <AmountField
                  label="Est. Value"
                  usd={newCustomer.estimated_value}
                  onChange={(estimated_value) => setNewCustomer({ ...newCustomer, estimated_value })}
                />
              </div>
              <textarea
                rows={2}
                placeholder="Notes..."
                value={newCustomer.notes}
                onChange={(e) => setNewCustomer({ ...newCustomer, notes: e.target.value })}
                className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
              />
              <ErrorMessage message={formError} />
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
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
                  <Plus className="inline h-3.5 w-3.5 mr-1" /> Create Customer
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
