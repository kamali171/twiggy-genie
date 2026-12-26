import React from 'react';
import { AlertOctagon, AlertTriangle, HelpCircle, ShieldCheck, Store } from 'lucide-react';

/**
 * Dynamic 4-state allergen safety badge:
 * 1. ALLERGEN CONFLICT (red) — restricted allergen present; blocked
 * 2. NO LISTED CONFLICT (emerald) — recorded data has no match; cross-contact unverified
 * 3. UNKNOWN (amber) — incomplete allergen metadata; verify with restaurant
 * 4. RESTAURANT CROSS-CONTACT (purple/orange) — restaurant reported cross-contact risk
 */
export function AllergenStatusBadge({ status, label, allergens = [], className = '' }) {
  if (status === 'conflict') {
    return (
      <span
        className={`inline-flex items-center gap-1 rounded-full bg-rose-100 border border-rose-300 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-rose-900 ${className}`}
      >
        <AlertOctagon className="h-3 w-3 shrink-0" />
        {label || 'ALLERGEN CONFLICT'}
      </span>
    );
  }
  if (status === 'unknown') {
    return (
      <span
        className={`inline-flex items-center gap-1 rounded-full bg-amber-100 border border-amber-300 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-amber-900 ${className}`}
      >
        <HelpCircle className="h-3 w-3 shrink-0" />
        {label || 'UNKNOWN'}
      </span>
    );
  }
  if (status === 'no_listed_conflict') {
    return (
      <span
        className={`inline-flex items-center gap-1 rounded-full bg-emerald-100 border border-emerald-300 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-emerald-900 ${className}`}
      >
        <ShieldCheck className="h-3 w-3 shrink-0" />
        {label || 'NO LISTED CONFLICT'}
      </span>
    );
  }
  if (allergens?.length) {
    return (
      <span
        className={`inline-flex items-center gap-1 rounded-full bg-cream-200 px-2 py-0.5 text-[10px] font-semibold text-forest-800 ${className}`}
      >
        <ShieldCheck className="h-3 w-3 shrink-0 text-emerald-700" />
        {allergens.join(', ')}
      </span>
    );
  }
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full bg-amber-100 border border-amber-300 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-amber-900 ${className}`}
    >
      <AlertTriangle className="h-3 w-3 shrink-0" />
      UNKNOWN
    </span>
  );
}

export function CrossContactBadge({ status, info, className = '' }) {
  if (status === 'reported' && info) {
    return (
      <div
        className={`flex items-start gap-1.5 rounded-xl border border-orange-300 bg-orange-50 px-2.5 py-1.5 text-[11px] text-orange-950 ${className}`}
      >
        <Store className="mt-0.5 h-3.5 w-3.5 shrink-0 text-orange-700" />
        <span>
          <strong className="uppercase tracking-wide">RESTAURANT CROSS-CONTACT:</strong> {info}
        </span>
      </div>
    );
  }
  return null;
}

export default AllergenStatusBadge;
