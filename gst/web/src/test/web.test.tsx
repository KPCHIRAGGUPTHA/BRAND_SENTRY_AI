import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Finding, Report } from '../api';
import { FindingCard, ReportBody, StatusCard } from '../components';
import { problemFindings } from '../findings';
import { inr, periodLabel, shortDate } from '../format';
import { setLocale, t } from '../i18n';
import { parseHash, scopeQuery } from '../router';
import SendToCa from '../screens/SendToCa';

const cite = { doc_id: 'cgst_rule_88d', title: 'CGST Rules — Rule 88D', source_url: 'https://example.invalid/88d', start: 10, end: 60, quote: 'When credit in FORM GSTR-3B exceeds credit in FORM GSTR-2B…' };

function finding(over: Partial<Finding>): Finding {
  return { check_id: 'C2', code: 'C2_EXCESS_ITC', light: 'red', amount_paise: 236000, text: 'Your 3B claims ₹2,360 more…', explanation: null, ...over };
}

function report(over: Partial<Report> = {}): Report {
  return {
    period: '2026-10', as_of: '2026-11-15', overall: 'red', match_summary: null, run_at: '', disclaimer: '', inputs_used: [], llm_used: false,
    summary: { red: 1, yellow: 1, late_fee_paise: 5000 },
    findings: [
      finding({ check_id: 'C3', code: 'C3_PROBABLE_MATCH', light: 'yellow', text: 'Yellow thing', items: [] }),
      finding({ text: 'Red thing' }),
      finding({ check_id: 'C6', code: 'C6_FILING_STATUS', light: 'green', text: 'GSTR-1: Filed on 10 Nov 2026' }),
    ],
    not_checked: [{ id: 'ITC_ISD', reason: 'not_in_v1', text: 'Credit from an ISD (4A4) — not checked in this version. Ask your CA.' }],
    ...over,
  };
}

describe('format', () => {
  it.each([[0, '₹0'], [45004, '₹450.04'], [12345678, '₹1,23,456.78'], [-72000, '-₹720']])('inr(%d) = %s', (p, s) => expect(inr(p)).toBe(s));
  it('dates and periods', () => {
    expect(shortDate('2026-11-20')).toBe('20 Nov 2026');
    expect(periodLabel('2026-03')).toBe('March 2026');
  });
});

describe('i18n', () => {
  it('fills placeholders and falls back to English', () => {
    setLocale('kn');
    expect(t('login.code_sent', { email: 'a@b.in' })).toContain('a@b.in');
    setLocale('en');
    expect(t('no.such.key')).toBe('no.such.key');
  });
});

describe('router scopes', () => {
  it('parses demo and CA client scopes', () => {
    expect(parseHash('#/month/2026-10/upload/5?demo=1')).toEqual({ parts: ['month', '2026-10', 'upload', '5'], demo: true });
    expect(parseHash('#/board?client=7')).toEqual({ parts: ['board'], demo: false, client: 7 });
    expect(parseHash('#/board?client=x')).toEqual({ parts: ['board'], demo: false });
    expect(scopeQuery({ client: 7 })).toBe('client=7');
    expect(scopeQuery({ demo: true })).toBe('demo=1');
    expect(scopeQuery({})).toBe('');
  });
});

describe('report display', () => {
  it('status card shows headline, counts and late fee from the API summary', () => {
    render(<StatusCard report={report()} />);
    expect(screen.getByText('Fix now before filing')).toBeTruthy();
    expect(screen.getByText('1 to fix · 1 to check')).toBeTruthy();
    expect(screen.getByText('Late fee so far: ₹50')).toBeTruthy();
  });

  it('lists fix-now first and hides green filing lines', () => {
    expect(problemFindings(report()).map((f) => f.text)).toEqual(['Red thing', 'Yellow thing']);
    render(<ReportBody report={report()} />);
    expect(screen.queryByText('GSTR-1: Filed on 10 Nov 2026')).toBeNull();
    expect(screen.getByText(/Credit from an ISD/)).toBeTruthy();
  });

  it('"Why?" shows the cited rule text and its source', () => {
    const f = finding({ explanation: { status: 'SUPPORTED', text: 'The GST system compares…', citations: [cite], source: 'template' } });
    render(<FindingCard f={f} />);
    fireEvent.click(screen.getByText('Why?'));
    expect(screen.getByText('The GST system compares…')).toBeTruthy();
    expect(screen.getByText(cite.quote)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Source: CGST Rules — Rule 88D' }).getAttribute('href')).toBe(cite.source_url);
  });

  it('unsupported explanations say "Ask your CA about this" and show no quote', () => {
    const f = finding({ explanation: { status: 'INSUFFICIENT_EVIDENCE', text: 'x', citations: [], source: 'ask_ca' } });
    render(<FindingCard f={f} />);
    expect(screen.getByText('Ask your CA about this')).toBeTruthy();
  });

  it('contradicted explanations also fall back to asking the CA', () => {
    const f = finding({ explanation: { status: 'CONTRADICTED', text: 'x', citations: [cite], source: 'ask_ca' } });
    render(<FindingCard f={f} />);
    expect(screen.getByText('Ask your CA about this')).toBeTruthy();
    expect(screen.queryByText(cite.quote)).toBeNull();
  });
});

describe('send to CA sheet', () => {
  it('asks for a check first when there is no report', () => {
    render(<SendToCa period="2026-10" hasReport={false} caEmail="" caPhone="" onClose={() => undefined} />);
    expect(screen.getByText('Run a check first, then you can send it.')).toBeTruthy();
  });
  it('offers a link and the ZIP when there is a report', () => {
    render(<SendToCa period="2026-10" hasReport caEmail="ca@x.in" caPhone="98000 00000" onClose={() => undefined} />);
    expect(screen.getByText('Create a link for my CA')).toBeTruthy();
    expect(screen.getByText('Download everything (ZIP)').getAttribute('href')).toBe('/api/v1/months/2026-10/bundle.zip');
  });
});
