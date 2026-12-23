import React, { useState } from 'react';
import {
  ArrowDownUp,
  Edit3,
  History,
  Plus,
  Search,
  Trash2,
  CheckCircle2,
} from 'lucide-react';
import { apiRequest } from '../api';
import { useCurrency } from '../currency';
import { useData, useSaving } from '../hooks';
import { InventoryTransaction, Product, Supplier, User } from '../types';
import { AmountField } from './AmountField';
import { ErrorMessage } from './ErrorMessage';

interface InventoryViewProps {
  user: User;
  refreshTrigger: number;
  onDataChanged: () => void;
}

export const InventoryView: React.FC<InventoryViewProps> = ({ user, refreshTrigger, onDataChanged }) => {
  const { formatMoney } = useCurrency();
  const [searchText, setSearchText] = useState('');
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('All');
  const [lowStockOnly, setLowStockOnly] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // Modals
  const [showAddModal, setShowAddModal] = useState(false);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [stockModalProduct, setStockModalProduct] = useState<Product | null>(null);
  const [showHistory, setShowHistory] = useState(false);

  const [formState, setFormState] = useState({
    name: '',
    sku: '',
    category: 'Machining',
    quantity: 10,
    unit_price: null as number | null,
    reorder_threshold: 10,
    unit: 'units',
    location: 'Main Warehouse',
    supplier_id: '',
  });

  const [stockOp, setStockOp] = useState({
    transaction_type: 'stock_out' as 'stock_in' | 'stock_out' | 'adjustment',
    quantity: 1,
    reason: '',
  });

  const canManageProducts = user.role === 'administrator' || user.role === 'manager';
  const canDeleteProducts = user.role === 'administrator';
  const { saving, runSave } = useSaving();

  const params = new URLSearchParams({ search, category, low_stock_only: String(lowStockOnly) });
  const productList = useData<{ items: Product[]; categories: string[] }>(`/api/inventory/products?${params}`, refreshTrigger);
  const supplierList = useData<{ items: Supplier[] }>(canManageProducts ? '/api/supply-chain/suppliers' : null, refreshTrigger);
  const ledger = useData<{ items: InventoryTransaction[] }>('/api/inventory/transactions?limit=30', refreshTrigger);
  const products = productList.data?.items ?? [];
  const categories = productList.data?.categories ?? [];
  const suppliers = supplierList.data?.items ?? [];
  const transactions = ledger.data?.items ?? [];
  const loadError = productList.error ?? supplierList.error ?? ledger.error;

  const refresh = async () => {
    await Promise.all([productList.reload(), ledger.reload()]);
    onDataChanged();
  };

  const handleSaveProduct = (e: React.FormEvent) => {
    e.preventDefault();
    return runSave(async () => {
      setFormError(null);
      try {
        const payload = {
          ...formState,
          quantity: Number(formState.quantity),
          reorder_threshold: Number(formState.reorder_threshold),
          supplier_id: formState.supplier_id ? Number(formState.supplier_id) : null,
        };
        if (editingProduct) {
          await apiRequest(`/api/inventory/products/${editingProduct.id}`, {
            method: 'PUT',
            body: JSON.stringify(payload),
          });
          setBanner(`Updated product ${payload.name}.`);
        } else {
          await apiRequest('/api/inventory/products', {
            method: 'POST',
            body: JSON.stringify(payload),
          });
          setBanner(`Created product ${payload.name}.`);
        }
        setShowAddModal(false);
        setEditingProduct(null);
        await refresh();
      } catch (err) {
        setFormError(err instanceof Error ? err.message : 'Failed to save product');
      }
    });
  };

  const handleDeleteProduct = (p: Product) => {
    if (!confirm(`Delete ${p.name} (${p.sku})?`)) return;
    return runSave(async () => {
      setError(null);
      try {
        await apiRequest(`/api/inventory/products/${p.id}`, { method: 'DELETE' });
        setBanner(`Deleted ${p.name}.`);
        await refresh();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Delete failed');
      }
    });
  };

  const handleStockOperation = (e: React.FormEvent) => {
    e.preventDefault();
    if (!stockModalProduct) return;
    return runSave(async () => {
      setFormError(null);
      try {
        const res = await apiRequest<{ product: Product; alert: { title: string } | null }>(
          `/api/inventory/products/${stockModalProduct.id}/stock`,
          {
            method: 'POST',
            body: JSON.stringify({
              transaction_type: stockOp.transaction_type,
              quantity: Number(stockOp.quantity),
              reason: stockOp.reason,
            }),
          }
        );
        setBanner(
          res.alert
            ? `Stock updated (${res.product.quantity} ${res.product.unit}). Alert generated: ${res.alert.title}`
            : `Stock updated for ${res.product.name}: ${res.product.quantity} ${res.product.unit}.`
        );
        setStockModalProduct(null);
        setStockOp({ transaction_type: 'stock_out', quantity: 1, reason: '' });
        await refresh();
      } catch (err) {
        setFormError(err instanceof Error ? err.message : 'Stock operation failed');
      }
    });
  };

  const openEditModal = (p: Product) => {
    setFormError(null);
    setEditingProduct(p);
    setFormState({
      name: p.name,
      sku: p.sku,
      category: p.category,
      quantity: p.quantity,
      unit_price: p.unit_price,
      reorder_threshold: p.reorder_threshold,
      unit: p.unit,
      location: p.location,
      supplier_id: p.supplier_id ? String(p.supplier_id) : '',
    });
    setShowAddModal(true);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">Inventory Management</h2>
          <p className="text-xs text-slate-400">Real-time SKU stock levels, transactions, and automated threshold alerts.</p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            onClick={() => setShowHistory(!showHistory)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-[#101A38] px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-cyan-400/50 cursor-pointer"
          >
            <History className="h-4 w-4 text-cyan-400" />
            {showHistory ? 'Hide Ledger' : 'Transaction History'}
          </button>
          {canManageProducts && (
            <button
              onClick={() => {
                setFormError(null);
                setEditingProduct(null);
                setFormState({
                  name: '',
                  sku: '',
                  category: 'Machining',
                  quantity: 20,
                  unit_price: null,
                  reorder_threshold: 10,
                  unit: 'units',
                  location: 'Main Warehouse',
                  supplier_id: suppliers[0] ? String(suppliers[0].id) : '',
                });
                setShowAddModal(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#2563EB] to-[#7C3AED] px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-blue-600/25 cursor-pointer"
            >
              <Plus className="h-4 w-4" /> Add Product
            </button>
          )}
        </div>
      </div>

      {banner && (
        <div className="rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-200 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 text-cyan-400 shrink-0" />
          <span>{banner}</span>
        </div>
      )}
      <ErrorMessage message={error ?? loadError} />

      {/* Filters */}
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
            placeholder="Search by product name or SKU..."
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            className="w-full rounded-xl bg-[#070B1A] border border-slate-700/80 pl-9 pr-3 py-1.5 text-sm text-white focus:border-cyan-400 focus:outline-none"
          />
        </form>
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="rounded-xl bg-[#070B1A] border border-slate-700/80 px-3 py-1.5 text-sm text-slate-200"
        >
          <option value="All">All Categories</option>
          {categories.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
        <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            checked={lowStockOnly}
            onChange={(e) => setLowStockOnly(e.target.checked)}
            className="rounded border-slate-600 bg-slate-900 text-cyan-500"
          />
          Low-Stock Only
        </label>
      </div>

      {/* Products Table */}
      <div className="glass-panel rounded-2xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-[#0B1228] text-xs uppercase text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-4 py-3">Product / SKU</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Available</th>
                <th className="px-4 py-3">Threshold</th>
                <th className="px-4 py-3">Unit Price</th>
                <th className="px-4 py-3">Supplier</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {!productList.data ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-400">Loading products...</td>
                </tr>
              ) : products.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-400">No products match your filter.</td>
                </tr>
              ) : (
                products.map((p) => {
                  const isLow = p.quantity < p.reorder_threshold;
                  return (
                    <tr key={p.id} className="hover:bg-slate-800/30 transition-colors">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-white">{p.name}</div>
                        <div className="text-xs text-slate-400">{p.sku} · {p.location}</div>
                      </td>
                      <td className="px-4 py-3 text-slate-300">{p.category}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                            isLow ? 'bg-rose-500/15 text-rose-300 border border-rose-500/30' : 'bg-emerald-500/15 text-emerald-300'
                          }`}
                        >
                          {p.quantity} {p.unit}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-slate-400">{p.reorder_threshold} {p.unit}</td>
                      <td className="px-4 py-3 text-slate-200">{formatMoney(p.unit_price, 2)}</td>
                      <td className="px-4 py-3 text-xs text-slate-400">{p.supplier_name || 'Unassigned'}</td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            onClick={() => {
                              setFormError(null);
                              setStockModalProduct(p);
                              setStockOp({ transaction_type: 'stock_out', quantity: 1, reason: '' });
                            }}
                            className="inline-flex items-center gap-1 rounded-lg bg-blue-600/20 border border-blue-500/30 px-2.5 py-1 text-xs font-medium text-cyan-300 hover:bg-blue-600/30 cursor-pointer"
                          >
                            <ArrowDownUp className="h-3.5 w-3.5" /> Stock
                          </button>
                          {canManageProducts && (
                            <button
                              onClick={() => openEditModal(p)}
                              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white cursor-pointer"
                              title="Edit product"
                            >
                              <Edit3 className="h-4 w-4" />
                            </button>
                          )}
                          {canDeleteProducts && (
                            <button
                              onClick={() => handleDeleteProduct(p)}
                              disabled={saving}
                              className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-500/20 hover:text-rose-300 cursor-pointer disabled:opacity-50"
                              title="Delete product"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Transaction History */}
      {showHistory && (
        <div className="glass-panel rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3">Recent Inventory Transactions</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-4">Product</th>
                  <th className="py-2 pr-4">Type</th>
                  <th className="py-2 pr-4">Delta</th>
                  <th className="py-2 pr-4">Balance</th>
                  <th className="py-2 pr-4">Reason</th>
                  <th className="py-2">Actor</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {transactions.map((t) => (
                  <tr key={t.id}>
                    <td className="py-2 pr-4 text-slate-200">{t.product_name} ({t.sku})</td>
                    <td className="py-2 pr-4 capitalize text-cyan-300">{t.transaction_type.replace('_', ' ')}</td>
                    <td className={`py-2 pr-4 font-semibold ${t.quantity_delta >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {t.quantity_delta >= 0 ? `+${t.quantity_delta}` : t.quantity_delta}
                    </td>
                    <td className="py-2 pr-4 text-slate-300">{t.previous_quantity} → {t.new_quantity}</td>
                    <td className="py-2 pr-4 text-slate-400">{t.reason}</td>
                    <td className="py-2 text-slate-400">{t.actor_name}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Add/Edit Product Modal */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="glass-panel w-full max-w-lg rounded-2xl p-6">
            <h3 className="text-lg font-bold text-white mb-4">
              {editingProduct ? `Edit ${editingProduct.name}` : 'Add New Product'}
            </h3>
            <form onSubmit={handleSaveProduct} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <input
                  required
                  placeholder="Product Name"
                  value={formState.name}
                  onChange={(e) => setFormState({ ...formState, name: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
                <input
                  required
                  disabled={!!editingProduct}
                  placeholder="SKU (e.g. OPX-100)"
                  value={formState.sku}
                  onChange={(e) => setFormState({ ...formState, sku: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white disabled:opacity-60"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input
                  required
                  placeholder="Category"
                  value={formState.category}
                  onChange={(e) => setFormState({ ...formState, category: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
                <input
                  required
                  placeholder="Location"
                  value={formState.location}
                  onChange={(e) => setFormState({ ...formState, location: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                {!editingProduct && (
                  <div>
                    <label className="text-[11px] text-slate-400">Initial Qty</label>
                    <input
                      type="number"
                      min={0}
                      required
                      value={formState.quantity}
                      onChange={(e) => setFormState({ ...formState, quantity: Number(e.target.value) })}
                      className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                    />
                  </div>
                )}
                <AmountField
                  label="Unit Price"
                  usd={formState.unit_price}
                  onChange={(unit_price) => setFormState({ ...formState, unit_price })}
                />
                <div>
                  <label className="text-[11px] text-slate-400">Reorder Threshold</label>
                  <input
                    type="number"
                    min={0}
                    required
                    value={formState.reorder_threshold}
                    onChange={(e) => setFormState({ ...formState, reorder_threshold: Number(e.target.value) })}
                    className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input
                  required
                  placeholder="Unit (e.g. units, rolls)"
                  value={formState.unit}
                  onChange={(e) => setFormState({ ...formState, unit: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
                <select
                  value={formState.supplier_id}
                  onChange={(e) => setFormState({ ...formState, supplier_id: e.target.value })}
                  className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                >
                  <option value="">No Supplier</option>
                  {suppliers.map((s) => (
                    <option key={s.id} value={s.id}>{s.name}</option>
                  ))}
                </select>
              </div>
              <ErrorMessage message={formError} />
              <div className="flex justify-end gap-2 pt-3">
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
                  Save Product
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Stock Operation Modal */}
      {stockModalProduct && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="glass-panel w-full max-w-md rounded-2xl p-6">
            <h3 className="text-lg font-bold text-white">Stock Operation: {stockModalProduct.name}</h3>
            <p className="text-xs text-slate-400 mt-1">
              Current available: {stockModalProduct.quantity} {stockModalProduct.unit} (Threshold: {stockModalProduct.reorder_threshold})
            </p>
            <form onSubmit={handleStockOperation} className="mt-4 space-y-3">
              <div>
                <label className="text-xs text-slate-300">Operation Type</label>
                <select
                  value={stockOp.transaction_type}
                  onChange={(e) => setStockOp({ ...stockOp, transaction_type: e.target.value as 'stock_in' | 'stock_out' | 'adjustment' })}
                  className="mt-1 w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                >
                  <option value="stock_in">Stock-In (Receive)</option>
                  <option value="stock_out">Stock-Out (Dispatch / Issue)</option>
                  {canManageProducts && <option value="adjustment">Stock Adjustment (Set Exact Count)</option>}
                </select>
              </div>
              <div>
                <label className="text-xs text-slate-300">
                  {stockOp.transaction_type === 'adjustment' ? 'New Exact Quantity' : 'Quantity'}
                </label>
                <input
                  type="number"
                  min={stockOp.transaction_type === 'adjustment' ? 0 : 1}
                  required
                  value={stockOp.quantity}
                  onChange={(e) => setStockOp({ ...stockOp, quantity: Number(e.target.value) })}
                  className="mt-1 w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-300">Reason / Reference</label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Assembly batch #42 or Cycle count"
                  value={stockOp.reason}
                  onChange={(e) => setStockOp({ ...stockOp, reason: e.target.value })}
                  className="mt-1 w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
                />
              </div>
              <ErrorMessage message={formError} />
              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setStockModalProduct(null)}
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
                  Apply Stock Change
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
