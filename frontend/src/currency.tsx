import React, { createContext, useContext, useState } from 'react';

export interface CountryCurrency {
  code: string;
  country: string;
  currency: string;
  locale: string;
  rateFromUsd: number;
}

export const COUNTRY_CURRENCIES: CountryCurrency[] = [
  { code: 'IN', country: 'India', currency: 'INR', locale: 'en-IN', rateFromUsd: 84.5 },
  { code: 'US', country: 'United States', currency: 'USD', locale: 'en-US', rateFromUsd: 1.0 },
  { code: 'GB', country: 'United Kingdom', currency: 'GBP', locale: 'en-GB', rateFromUsd: 0.79 },
  { code: 'EU', country: 'Europe (Eurozone)', currency: 'EUR', locale: 'de-DE', rateFromUsd: 0.92 },
  { code: 'JP', country: 'Japan', currency: 'JPY', locale: 'ja-JP', rateFromUsd: 154.0 },
  { code: 'SG', country: 'Singapore', currency: 'SGD', locale: 'en-SG', rateFromUsd: 1.34 },
  { code: 'AE', country: 'UAE', currency: 'AED', locale: 'en-AE', rateFromUsd: 3.67 },
];

const STORAGE_KEY = 'operix_country_currency';

function detectInitialCountry(): string {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved && COUNTRY_CURRENCIES.some((c) => c.code === saved)) {
    return saved;
  }
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
    if (tz.includes('Kolkata') || tz.includes('Calcutta') || navigator.language.endsWith('-IN')) return 'IN';
    if (tz.includes('London') || navigator.language.endsWith('-GB')) return 'GB';
    if (tz.includes('Tokyo') || navigator.language.startsWith('ja')) return 'JP';
    if (tz.includes('Singapore')) return 'SG';
    if (tz.includes('Dubai')) return 'AE';
    if (tz.startsWith('Europe/')) return 'EU';
  } catch {
    // fallback
  }
  return 'US';
}

interface CurrencyContextValue {
  countryCode: string;
  current: CountryCurrency;
  setCountryCode: (code: string) => void;
  formatMoney: (usdAmount: number, decimals?: number, currencyDisplay?: 'symbol' | 'code') => string;
  convertAmount: (usdAmount: number) => number;
  toUsd: (amount: number) => number;
  /** For texts from the backend, which write amounts as $1,234.50. */
  convertAmountsIn: (text: string) => string;
}

const CurrencyContext = createContext<CurrencyContextValue | null>(null);

export const CurrencyProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [countryCode, setCountryCodeState] = useState<string>(detectInitialCountry);

  const setCountryCode = (code: string) => {
    localStorage.setItem(STORAGE_KEY, code);
    setCountryCodeState(code);
  };

  const current = COUNTRY_CURRENCIES.find((c) => c.code === countryCode) || COUNTRY_CURRENCIES[1];

  const convertAmount = (usdAmount: number) => usdAmount * current.rateFromUsd;
  const toUsd = (amount: number) => amount / current.rateFromUsd;

  const formatMoney = (usdAmount: number, decimals = 0, currencyDisplay: 'symbol' | 'code' = 'symbol') => {
    const converted = convertAmount(usdAmount);
    const maxFrac = current.currency === 'JPY' ? 0 : decimals;
    return new Intl.NumberFormat(current.locale, {
      style: 'currency',
      currency: current.currency,
      currencyDisplay,
      minimumFractionDigits: maxFrac,
      maximumFractionDigits: maxFrac,
    }).format(converted);
  };

  const convertAmountsIn = (text: string) =>
    text.replace(/\$([\d,]+\.\d{2})/g, (_, amount: string) => formatMoney(Number(amount.replace(/,/g, '')), 2));

  return (
    <CurrencyContext.Provider
      value={{ countryCode, current, setCountryCode, formatMoney, convertAmount, toUsd, convertAmountsIn }}
    >
      {children}
    </CurrencyContext.Provider>
  );
};

export function useCurrency(): CurrencyContextValue {
  const ctx = useContext(CurrencyContext);
  if (!ctx) {
    throw new Error('useCurrency must be used within CurrencyProvider');
  }
  return ctx;
}
