import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import WhatsAppOptIn from '../screens/WhatsAppOptIn';

const off = { phone: '', has_phone: false, opted_in: false, opted_in_at: null, consent_text: 'Send me GST reminders… I can reply STOP any time to stop.', consent_version: '2026-12-01', mode: 'dry_run' };

function mockFetch(responses: unknown[]) {
  const calls: { url: string; body?: string }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, body: init?.body as string | undefined });
    return new Response(JSON.stringify(responses.shift()), { status: 200 });
  }));
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe('WhatsApp opt-in', () => {
  it('needs the consent box ticked before turning on, and sends consent explicitly', async () => {
    const calls = mockFetch([off, { ...off, opted_in: true, phone: '+91 ••••• 00001', has_phone: true }]);
    render(<WhatsAppOptIn title="WhatsApp reminders" />);
    const button = await screen.findByRole('button', { name: 'Turn on WhatsApp reminders' });
    fireEvent.change(screen.getByLabelText('Your WhatsApp number'), { target: { value: '9800000001' } });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('checkbox'));
    expect((button as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(button);
    await screen.findByText('WhatsApp reminders are on for +91 ••••• 00001.');
    expect(JSON.parse(calls[1].body!)).toEqual({ phone: '9800000001', opt_in: true, consent: true });
    expect(screen.getByText("Test mode: WhatsApp messages are not sent yet; you'll get email.")).toBeTruthy();
  });

  it('shows the consent text from the server (the version that gets stored)', async () => {
    mockFetch([off]);
    render(<WhatsAppOptIn title="x" />);
    await waitFor(() => expect(screen.getByText(off.consent_text)).toBeTruthy());
  });
});
