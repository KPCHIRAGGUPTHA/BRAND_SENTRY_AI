import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import clean from '../../../tests/golden/2026-09-clean/expected_report.json';
import purchases from '../../../tests/golden/2026-10-purchases/expected_report.json';
import sales from '../../../tests/golden/2026-10-sales/expected_report.json';
import sparse from '../../../tests/golden/2026-08-sparse/expected_report.json';
import type { Report } from '../api';
import { notCheckedLine, problemFindings, sentence, summaryCounts } from '../findings';
import { inr, periodLabel, shortDate } from '../format';
import { setLocale, t } from '../i18n';
import en from '../strings/en.json';
import { parseHash } from '../router';
import { StatusCard } from '../screens/MonthScreen';

const GOLDEN = [clean, purchases, sales, sparse] as unknown as Report[];

describe('format', () => {
  it.each([
    [0, '₹0'], [5000, '₹50'], [45004, '₹450.04'], [200000, '₹2,000'], [12345678, '₹1,23,456.78'],
    [1000000000, '₹1,00,00,000'], [-72000, '-₹720'], [5, '₹0.05'],
  ])('inr(%d) = %s (same as the Python formatter)', (paise, text) => {
    expect(inr(paise)).toBe(text);
  });
  it('dates and periods', () => {
    expect(shortDate('2026-11-20')).toBe('20 Nov 2026');
    expect(periodLabel('2026-03')).toBe('March 2026');
  });
});

describe('i18n', () => {
  it('fills placeholders and falls back to English', () => {
    setLocale('kn');
    expect(t('login.code_sent', { email: 'a@b.in' })).toContain('a@b.in');
    setLocale('xx');
    expect(t('ret.GSTR1')).toBe('GSTR-1');
    expect(t('no.such.key')).toBe('no.such.key');
    setLocale('en');
  });
});

describe('findings in plain sentences', () => {
  it('every finding in every golden month has a complete English sentence', () => {
    for (const report of GOLDEN) {
      for (const f of report.findings) {
        const s = sentence(f);
        expect(s, f.code).not.toMatch(/\{\w+\}/);
        expect(s, f.code).not.toMatch(/^f\./);
        expect(s.length, f.code).toBeGreaterThan(20);
      }
      for (const n of report.not_checked) {
        const line = notCheckedLine(n);
        expect(line, n.id).not.toMatch(/\{\w+\}|nc\.(what|input)\./);
      }
    }
  });

  it('every finding code the engine can emit has a string', () => {
    const codes = ['C1_OUTWARD_GAP', 'C1_3B_HIGHER', 'C1_RCM_LIABILITY_GAP', 'C2_EXCESS_ITC', 'C2_ITC_NOT_CLAIMED',
      'C3_MISSING_IN_2B', 'C3_PROBABLE_MATCH', 'C3_IMS_PENDING', 'C3_IMS_REJECTED', 'C4_CREDIT_NOTE_NOT_IN_BOOKS',
      'C4_NOT_IN_BOOKS', 'C5_FIX_GSTR1_BEFORE_3B', 'C6_TIME_BAR', 'C7_OUTWARD_HEAD_MISMATCH', 'C7_ITC_HEAD_MISMATCH',
      'C7_INVOICE_HEAD_MISMATCH'];
    for (const c of codes) expect(Object.keys(en)).toContain(`f.${c}`);
  });

  it('purchase month reads correctly', () => {
    const p = GOLDEN[1];
    const byCode = Object.fromEntries(p.findings.map((f) => [f.code, f]));
    expect(sentence(byCode.C2_EXCESS_ITC)).toBe(
      'Your 3B claims ₹2,360 more input tax credit than your GSTR-2B allows. This can bring an automatic notice (DRC-01C).');
    expect(sentence(byCode.C3_MISSING_IN_2B)).toContain('2 purchase bill(s) with ₹2,160 tax');
    expect(sentence(byCode.C7_ITC_HEAD_MISMATCH)).toBe('₹5,400 of credit is claimed as CGST + SGST, but GSTR-2B shows it as IGST.');
    expect(sentence(byCode.C4_CREDIT_NOTE_NOT_IN_BOOKS)).toContain('₹360');
  });

  it('green filing lines are left out of the problem list; counts and fees add up', () => {
    expect(problemFindings(GOLDEN[0])).toEqual([]);
    const lights = problemFindings(GOLDEN[1]).map((f) => f.light);
    expect(lights).toEqual([...lights].sort((a, b) => (a === 'red' ? 0 : 1) - (b === 'red' ? 0 : 1)));  // red first
    expect(lights[0]).toBe('red');
    expect(summaryCounts(GOLDEN[3])).toEqual({ red: 2, yellow: 0, lateFee: 735000 });
    expect(notCheckedLine({ id: 'C2', reason: 'missing_input', upload: ['gstr2b'] }))
      .toBe('Input tax credit vs GSTR-2B not checked — upload your GSTR-2B to check this.');
    expect(notCheckedLine({ id: 'ITC_ISD', reason: 'not_in_v1' })).toBe('Credit from an ISD (4A4) — not checked in this version. Ask your CA.');
  });
});

describe('status card', () => {
  it('shows red headline, counts and late fee', () => {
    render(<StatusCard report={GOLDEN[2]} />);
    expect(screen.getByText('Fix now before filing')).toBeTruthy();
    expect(screen.getByText('4 to fix · 1 to check')).toBeTruthy();
    expect(screen.getByText('Late fee so far: ₹50')).toBeTruthy();
  });
  it('green month says it looks safe', () => {
    render(<StatusCard report={GOLDEN[0]} />);
    expect(screen.getByText('Looks safe')).toBeTruthy();
  });
  it('no report yet', () => {
    render(<StatusCard report={null} />);
    expect(screen.getByText('Not checked yet')).toBeTruthy();
  });
});

describe('router', () => {
  it('parses demo mode and parts', () => {
    expect(parseHash('#/month/2026-10/upload/5?demo=1')).toEqual({ parts: ['month', '2026-10', 'upload', '5'], demo: true });
    expect(parseHash('')).toEqual({ parts: [], demo: false });
  });
});
