import { useBilling } from "../components/Billing";
import { SUPPORT_EMAIL } from "../contact";
import { Privacy as PrivacyText } from "./Terms";

function Head({ title, lede }: { title: string; lede: string }) {
  return (
    <div className="pagehead">
      <div>
        <h1>{title}</h1>
        <p>{lede}</p>
        <p className="small muted">See the full <a href="#/terms">Terms</a> for the current policy.</p>
      </div>
    </div>
  );
}

/** #/privacy: what FlowRadar keeps and why (same text as the privacy part of the Terms). */
export function PrivacyPage() {
  const b = useBilling();
  return (
    <div className="page">
      <Head title="Privacy" lede="What FlowRadar keeps about you, and why." />
      <PrivacyText b={b} />
    </div>
  );
}

/** #/refunds: when a payment is refunded and how to ask (matches section 5 of the Terms). */
export function RefundsPage() {
  const b = useBilling();
  const email = b?.contact || SUPPORT_EMAIL;
  return (
    <div className="page">
      <Head title="Refunds" lede="When we refund a payment, and how to ask." />
      <div className="terms">
        <h4>When we refund</h4>
        <p>Access starts as soon as a payment is confirmed, so payments are generally not refundable. We refund in USDT, to an address you give us, when:</p>
        <ul>
          <li>you paid twice for the same plan,</li>
          <li>you paid more than the amount shown at checkout, or</li>
          <li>the service was unavailable for most of your paid period.</li>
        </ul>
        <h4>How to ask</h4>
        <p>For duplicate payments or overpayments, email us within 7 days of payment. For downtime, email us within 7 days after your paid period ends.</p>
        <p>Email <a href={`mailto:${email}?subject=${encodeURIComponent("FlowRadar refund")}`}>{email}</a> with the plan and payment date. For UPI, include the UTR. For USDT, include the transaction link and refund address. Never send a PIN or password.</p>
        <h4>Good to know</h4>
        <ul>
          <li>Plans never renew by themselves, so nothing is ever charged automatically.</li>
          <li>Blockchain payments cannot be reversed by us. Sending the wrong coin or using the wrong network can lose the money.</li>
        </ul>
      </div>
    </div>
  );
}
