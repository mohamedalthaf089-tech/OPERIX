import React from 'react';

/** Error box for pages and pop-up forms. A pop-up needs its own, because it covers the page's. */
export const ErrorMessage: React.FC<{ message: string | null }> = ({ message }) =>
  message && (
    <div role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
      {message}
    </div>
  );
