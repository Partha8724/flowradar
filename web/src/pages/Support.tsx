import { useBilling } from "../components/Billing";
import { Icon } from "../components/Icon";
import { SUPPORT_EMAIL, telegramUrl } from "../contact";
import { showTour } from "../components/Tour";

/** Customer support: a real person on email and Telegram, any hour, plus answers to the questions people ask most. */
export default function Support() {
  const b = useBilling();
  const email = b?.contact || SUPPORT_EMAIL;
  const tg = b?.telegram?.replace(/^@/, "") || "";

  return (
    <div className="page support">
      <div className="pagehead">
        <div>
          <h1 className="display">Help, any hour.</h1>
          <p className="lede">A real person answers 24/7. Write by email{tg ? " or on Telegram" : ""}.</p>
        </div>
      </div>

      <div className={`contactgrid ${tg ? "two" : ""}`}>
        <section className="card contactcard">
          <span className="contactico"><Icon name="mail" size={20} /></span>
          <h2>Email</h2>
          <p className="contactaddr">{email}</p>
          <a className="btn-white" href={`mailto:${email}?subject=${encodeURIComponent("FlowRadar help")}`}>Write an email</a>
          <p className="small muted">Best for payments, refunds and receipts.</p>
        </section>
        {tg && (
          <section className="card contactcard">
            <span className="contactico"><Icon name="send" size={20} /></span>
            <h2>Telegram</h2>
            <p className="contactaddr">@{tg}</p>
            <a className="btn-white" href={telegramUrl(tg)} target="_blank" rel="noreferrer">Message on Telegram</a>
            <p className="small muted">Best for quick questions.</p>
          </section>
        )}
      </div>

      <section className="safety">
        <Icon name="shield" size={20} />
        <p>
          <b>We never ask for your Binance password, API secret, 2-step code or seed phrase.</b> Anyone who does is not us.
          {tg ? <> Our only Telegram is <b>@{tg}</b>; we never message you first.</> : null}
        </p>
      </section>

      <div className="sectiontitle">
        <h2>Send this with your message</h2>
      </div>
      <ul className="sendlist">
        <li><b>A payment problem:</b> the transaction link (or TXID) and which plan you bought.</li>
        <li><b>Something looks wrong:</b> the page and a screenshot.</li>
        <li><b>A trading question:</b> the coin and the time it happened.</li>
      </ul>

      <div className="sectiontitle">
        <h2>Common questions</h2>
        <p><button className="linkish" onClick={showTour}>Show the tour again</button></p>
      </div>
      <div className="faq">
        <details>
          <summary>I paid but my plan did not start</summary>
          <p>Plans start on their own once the blockchain confirms the payment, usually within a few minutes, so keep the checkout open. If it still has not started, send us the transaction link and we will switch it on by hand.</p>
        </details>
        <details>
          <summary>I lost my license key</summary>
          <p>Send us the transaction link of your payment and we will send a new key for the days you have left.</p>
        </details>
        <details>
          <summary>How do I use my plan on another phone or computer?</summary>
          <p>Open <a href="#/pricing">Pricing</a>, find "I have a license key" and paste the key you got after paying.</p>
        </details>
        <details>
          <summary>Does my plan renew by itself?</summary>
          <p>No. Nothing is ever charged automatically. When the days run out, the plan simply ends.</p>
        </details>
        <details>
          <summary>Can I get a refund?</summary>
          <p>Access starts straight away, so payments are generally not refundable. We do refund if you paid twice for the same plan, paid more than the amount shown, or the service was down for most of your paid days. Write within 7 days of paying. The full rules are in the <a href="#/terms">Terms</a>.</p>
        </details>
        <details>
          <summary>Is my Binance key safe here?</summary>
          <p>The secret is stored encrypted on the server and never sent back to your browser. Keys that can withdraw money are refused. Disconnecting on the Trade page deletes it.</p>
        </details>
      </div>
    </div>
  );
}
