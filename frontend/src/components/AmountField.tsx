import React from 'react';
import { useCurrency } from '../currency';

interface AmountFieldProps {
  label: string;
  /** In dollars, as amounts are stored. Null while the field is empty. */
  usd: number | null;
  onChange: (usd: number | null) => void;
}

/** An amount that is shown and typed in the currency chosen at the top of the page. */
export const AmountField: React.FC<AmountFieldProps> = ({ label, usd, onChange }) => {
  const { current, convertAmount, toUsd } = useCurrency();
  return (
    <label className="block text-[11px] text-slate-400">
      {label} ({current.currency})
      <input
        key={current.currency} // a new field, filled in again, when the currency is switched
        type="number"
        min={0}
        max={convertAmount(1_000_000_000)}
        step="0.01"
        required
        defaultValue={usd === null ? '' : convertAmount(usd).toFixed(2)}
        onChange={(e) => onChange(e.target.value === '' ? null : toUsd(Number(e.target.value)))}
        className="w-full rounded-xl bg-[#070B1A] border border-slate-700 px-3 py-2 text-sm text-white"
      />
    </label>
  );
};
