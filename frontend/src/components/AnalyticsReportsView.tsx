import React, { useState } from 'react';
import { Download, FileText, Filter } from 'lucide-react';
import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { downloadCsvReport } from '../api';
import { useCurrency } from '../currency';
import { useData } from '../hooks';
import { AiInsightsView } from './AiInsightsView';
import { ErrorMessage } from './ErrorMessage';

interface AnalyticsPayload {
  generated_at: string;
  categories: string[];
  departments: string[];
  inventory_by_category: Array<{ category: string; sku_count: number; total_units: number; total_value: number }>;
  attendance_by_department: Array<{ department: string; headcount: number; present_records: number; absent_records: number }>;
  crm_pipeline: Array<{ status: string; accounts: number; pipeline_value: number }>;
  supply_chain_spend: Array<{ status: string; order_count: number; total_spend: number }>;
}

interface AnalyticsReportsViewProps {
  mode: 'analytics' | 'reports';
  refreshTrigger: number;
}

export const AnalyticsReportsView: React.FC<AnalyticsReportsViewProps> = ({ mode, refreshTrigger }) => {
  const { formatMoney, convertAmount, current } = useCurrency();
  const [category, setCategory] = useState('All');
  const [department, setDepartment] = useState('All');
  const [days, setDays] = useState(30);
  const [exporting, setExporting] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  const params = new URLSearchParams({ category, department, days: String(days) });
  const { data, isCurrent, error } = useData<AnalyticsPayload>(`/api/analytics?${params}`, refreshTrigger);

  const handleCsvExport = async (reportType: string) => {
    setExporting(reportType);
    setExportError(null);
    try {
      await downloadCsvReport(reportType);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : 'Failed to export CSV report');
    } finally {
      setExporting(null);
    }
  };

  const handlePdfExport = () => {
    if (!data) return;
    const doc = new jsPDF();
    doc.setFontSize(16);
    doc.text('OPERIX — Executive Operational Report', 14, 18);
    doc.setFontSize(10);
    doc.text(`Generated: ${new Date(data.generated_at).toLocaleString()} | Window: Last ${days} days`, 14, 25);

    autoTable(doc, {
      startY: 32,
      head: [['Inventory Category', 'SKUs', 'Total Units', `Total Value (${current.currency})`]],
      // The PDF's built-in font has no rupee or yen sign, so print the currency code instead.
      body: data.inventory_by_category.map((r) => [r.category, r.sku_count, r.total_units, formatMoney(r.total_value, 2, 'code')]),
    });

    const finalY = (doc as unknown as { lastAutoTable?: { finalY: number } }).lastAutoTable?.finalY || 80;
    autoTable(doc, {
      startY: finalY + 10,
      head: [['Department', 'Headcount', 'Present Records', 'Absent Records']],
      body: data.attendance_by_department.map((r) => [r.department, r.headcount, r.present_records, r.absent_records]),
    });

    doc.save('operix-executive-report.pdf');
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">
            {mode === 'analytics' ? 'Analytics & AI Intelligence' : 'Operational Reports & Exports'}
          </h2>
          <p className="text-xs text-slate-400">
            Cross-departmental performance metrics with live CSV & PDF export.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handlePdfExport}
            disabled={!isCurrent}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#2563EB] to-[#7C3AED] px-4 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
          >
            <FileText className="h-4 w-4" /> Export PDF Summary
          </button>
        </div>
      </div>

      <ErrorMessage message={exportError ?? error} />

      {/* Filters */}
      <div className="glass-panel rounded-2xl p-4 flex flex-wrap items-center gap-3">
        <Filter className="h-4 w-4 text-cyan-400" />
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-1.5 text-xs text-slate-200"
        >
          <option value="All">All Inventory Categories</option>
          {data?.categories.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>

        <select
          value={department}
          onChange={(e) => setDepartment(e.target.value)}
          className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-1.5 text-xs text-slate-200"
        >
          <option value="All">All Departments</option>
          {data?.departments.map((d) => (
            <option key={d} value={d}>{d}</option>
          ))}
        </select>

        <select
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          className="rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-1.5 text-xs text-slate-200"
        >
          <option value={7}>Last 7 Days</option>
          <option value={30}>Last 30 Days</option>
          <option value={90}>Last 90 Days</option>
        </select>
      </div>

      {/* CSV Export Cards for Reports */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { key: 'inventory', label: 'Inventory Valuation CSV', desc: 'SKUs, quantities, thresholds & locations' },
          { key: 'customers', label: 'CRM Pipeline CSV', desc: 'Accounts, enquiries & follow-up dates' },
          { key: 'orders', label: 'Supply Chain Orders CSV', desc: 'PO numbers, carriers, status & spend' },
          { key: 'attendance', label: 'Workforce Attendance CSV', desc: 'Employee check-ins, check-outs & status' },
        ].map((rep) => (
          <div key={rep.key} className="glass-card rounded-2xl p-4 flex flex-col justify-between gap-3">
            <div>
              <div className="text-sm font-semibold text-white">{rep.label}</div>
              <div className="text-xs text-slate-400 mt-1">{rep.desc}</div>
            </div>
            <button
              onClick={() => handleCsvExport(rep.key)}
              disabled={exporting === rep.key}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-700 bg-[#070B1A] py-2 text-xs font-medium text-cyan-300 hover:border-cyan-400/50 cursor-pointer"
            >
              <Download className="h-3.5 w-3.5" />
              {exporting === rep.key ? 'Exporting...' : 'Download CSV'}
            </button>
          </div>
        ))}
      </div>

      {data && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="glass-panel rounded-2xl p-5">
            <h3 className="text-sm font-semibold text-white mb-4">Inventory Value by Category ({current.currency})</h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.inventory_by_category.map((r) => ({ ...r, total_value: Math.round(convertAmount(r.total_value)) }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis dataKey="category" stroke="#64748B" fontSize={11} />
                  <YAxis stroke="#64748B" fontSize={11} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#141418', borderColor: 'rgba(255,255,255,0.28)', borderRadius: 12, color: '#FFFFFF' }}
                    itemStyle={{ color: '#FFFFFF', fontWeight: 600 }}
                    labelStyle={{ color: '#06D6F5', fontWeight: 600 }}
                  />
                  <Bar dataKey="total_value" name={`Value (${current.currency})`} fill="#06D6F5" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="glass-panel rounded-2xl p-5">
            <h3 className="text-sm font-semibold text-white mb-4">Department Attendance Summary</h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.attendance_by_department}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis dataKey="department" stroke="#64748B" fontSize={11} />
                  <YAxis stroke="#64748B" fontSize={11} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#141418', borderColor: 'rgba(255,255,255,0.28)', borderRadius: 12, color: '#FFFFFF' }}
                    itemStyle={{ color: '#FFFFFF', fontWeight: 600 }}
                    labelStyle={{ color: '#06D6F5', fontWeight: 600 }}
                  />
                  <Bar dataKey="present_records" name="Present" fill="#10B981" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="absent_records" name="Absent" fill="#EF4444" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {mode === 'analytics' && <AiInsightsView refreshTrigger={refreshTrigger} />}
    </div>
  );
};
