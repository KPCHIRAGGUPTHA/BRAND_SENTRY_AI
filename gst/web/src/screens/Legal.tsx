/* DRAFT legal pages for Chirag's review. Plain English. Placeholders in [square brackets] must be filled in. */
import { t } from '../i18n';

function Page({ title, updated, children }: { title: string; updated: string; children: React.ReactNode }) {
  return (
    <>
      <div className="topbar">
        <button className="link" onClick={() => window.history.back()}>{t('legal.back')}</button>
        <h1>{title}</h1>
        <span />
      </div>
      <div className="card legal">
        <p className="draft">{t('legal.draft')}</p>
        <p className="muted small">Last updated: {updated}</p>
        {children}
      </div>
    </>
  );
}

export function Privacy() {
  return (
    <Page title="Privacy Policy" updated="1 December 2026 (draft)">
      <p>Notice Shield is run by <b>[legal entity name]</b>, <b>[address]</b> ("we"). This page explains what we collect, why, who we share it with, and how to delete it.</p>

      <h2>What we collect</h2>
      <ul>
        <li><b>Your account:</b> your email address, used to send sign-in codes.</li>
        <li><b>Your business:</b> name, GSTIN, state, type of business and turnover band.</li>
        <li><b>Your CA's contact details</b>, if you add them.</li>
        <li><b>Files you upload</b> (sales and purchase registers, GSTR-2B) and <b>return figures you type</b>.</li>
        <li><b>Reports we create</b> from them: findings, late-fee estimates, explanations.</li>
        <li><b>Your WhatsApp number and consent</b>, only if you choose WhatsApp reminders. We record when you agreed and to which wording.</li>
        <li><b>Security and usage records:</b> sign-in attempts, IP addresses in security logs, and simple in-app events (for example "report viewed"). We use no third-party analytics or ads.</li>
      </ul>

      <h2>Why we use it</h2>
      <p>To check your GST data before you file, show you the results, remind you of due dates, let your CA see your months when you invite them, and keep the service secure. We do not sell your data or use it for advertising.</p>

      <h2>Who else handles it</h2>
      <p>We use these service providers to run Notice Shield. Some may store or process data outside India.</p>
      <ul>
        <li><b>Render</b> (hosting) and <b>Neon</b> (database).</li>
        <li><b>[email provider]</b> to send sign-in codes and reminders.</li>
        <li><b>Meta (WhatsApp)</b>, only if you turn on WhatsApp reminders.</li>
        <li><b>Google (Gemini)</b>, only if you turn on "Simpler wording with AI". It receives only the finding and its amounts, never your files, names or GSTINs.</li>
        <li><b>Sentry</b> for error reports, with emails, phone numbers, GSTINs and file contents removed.</li>
      </ul>
      <p>Your data is also shared with <b>people you choose</b>: your CA when you invite them, and anyone you send a share link to. Share links expire after 7 days unless you stop them sooner, and never include your original files.</p>

      <h2>How we protect it</h2>
      <p>Uploaded files and typed figures are encrypted in our database. Connections use HTTPS. Access to your business is limited to you and the CA you invite, and access is logged.</p>

      <h2>How long we keep it</h2>
      <p>We keep your data until you delete it. <b>Settings → Delete all my data</b> removes your business, files, figures, reports, share links, CA access and WhatsApp settings from our live database immediately. We keep only a record that an account was deleted, with nothing identifying. Copies in our database provider's backups disappear when its backup window passes ([N days]).</p>

      <h2>Your choices</h2>
      <ul>
        <li>See and correct your details in the app.</li>
        <li>Stop WhatsApp messages any time: reply STOP, or switch them off in Settings.</li>
        <li>Delete everything from Settings.</li>
        <li>For any other request or complaint, write to our grievance contact: <b>[name, email]</b>.</li>
      </ul>
      <p>We aim to follow India's Digital Personal Data Protection Act, 2023. [To be reviewed with a lawyer.]</p>

      <h2>Children</h2>
      <p>Notice Shield is for businesses and is not meant for anyone under 18.</p>

      <h2>Changes</h2>
      <p>If we change this policy we'll update this page and tell you in the app before the change applies.</p>
    </Page>
  );
}

export function Terms() {
  return (
    <Page title="Terms of Use" updated="1 December 2026 (draft)">
      <p>These terms are between you and <b>[legal entity name]</b> ("we"). By using Notice Shield you agree to them.</p>

      <h2>What Notice Shield is</h2>
      <p>A tool that compares the GST data you give it, estimates late fees and interest, and helps you prepare information for your Chartered Accountant. It does not file returns, connect to the GST portal, or replace your CA.</p>

      <h2>Estimates, not tax advice</h2>
      <p>Results are estimates to help you and your CA. They depend on the data you provide and on rules that can change. They may be incomplete or wrong. Always confirm with your CA before filing. We are not responsible for notices, penalties, interest or late fees.</p>

      <h2>Your responsibilities</h2>
      <ul>
        <li>Give accurate information, and only upload data you are allowed to share.</li>
        <li>Keep access to your email account secure, since sign-in codes are sent there.</li>
        <li>Only invite people you trust, and stop share links you no longer need.</li>
        <li>Use the service lawfully. Don't try to access other people's data or disrupt the service.</li>
      </ul>

      <h2>Your data</h2>
      <p>Your data stays yours. You let us store and process it only to provide the service, as described in the Privacy Policy. You can delete it any time.</p>

      <h2>Availability and price</h2>
      <p>Notice Shield is currently [free / priced as shown in the app]. We try to keep it available but can't promise it will always work without interruption.</p>

      <h2>Limits on our liability</h2>
      <p>To the extent the law allows, we are not liable for indirect or consequential losses, and our total liability is limited to [the amount you paid us in the last 12 months]. [To be reviewed with a lawyer.]</p>

      <h2>Ending</h2>
      <p>You can stop using Notice Shield and delete your data at any time. We may suspend accounts that misuse the service.</p>

      <h2>Law</h2>
      <p>These terms are governed by the laws of India. Courts at <b>[city]</b> have jurisdiction.</p>

      <h2>Contact</h2>
      <p><b>[support email]</b></p>
    </Page>
  );
}
