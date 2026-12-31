import { type Billing, trialLength, useBilling } from "../components/Billing";
import { SUPPORT_EMAIL } from "../contact";
export const TERMS_VERSION = "2026-12-31.2"; // must match TERMS_VERSION in backend/flowradar/server.py

/** Terms & Conditions for real-money trading. Shown in full on #/terms and inside the connect form. */
export function TermsText() {
  return (
    <div className="terms">
      <p className="muted small">Version {TERMS_VERSION}. Please read all of it before you connect a real-money Binance key.</p>

      <h4>1. What FlowRadar is</h4>
      <p>
        FlowRadar is software that shows live market data from Binance and lets you send orders to <b>your own</b> Binance account
        through <b>your own</b> API key. It is not a broker, exchange, bank, investment adviser or fund manager. It never holds your
        money: your funds stay in your Binance account at all times.
      </p>

      <h4>2. Not financial advice</h4>
      <p>
        Nothing on this site - heatmaps, signals, "heavy buying", whale alerts, big-trader positions, AI bot guesses or anything
        else - is financial, investment, legal or tax advice, or a recommendation to buy or sell anything. Order flow shows what
        other traders did; it does not predict what the price will do.
      </p>

      <h4>3. Risk of loss</h4>
      <p>
        Crypto trading is very risky. Prices can move fast and you can lose part or all of the money you trade. Futures and
        leverage can lose more quickly, and positions can be liquidated. Only trade money you can afford to lose. Past results,
        demo results and AI-bot accuracy do not guarantee future results.
      </p>

      <h4>4. You decide every real order</h4>
      <p>
        Every real-money order is placed only when you review it, press Confirm and enter your PIN. The AI bot does not trade
        real money. You are fully responsible for every order sent with your key, including mistakes in size, price, side or coin.
      </p>

      <h4>5. Your API key and its security</h4>
      <ul>
        <li>Create a key only with <b>Enable Reading</b> and the trading you want (<b>Spot &amp; Margin Trading</b> and/or <b>Futures</b>).</li>
        <li><b>Never enable withdrawals.</b> FlowRadar refuses keys that can withdraw.</li>
        <li>Where possible, restrict the key to this server's IP address on Binance.</li>
        <li>
          Your secret key is stored encrypted on the server that runs this website, and is used only to sign your orders.
          The person or company that runs this server could technically use it. Only connect a key to a server whose operator
          you trust.
        </li>
        <li>Anyone with access to this browser could use the connected key together with your PIN. Keep your device and PIN private.</li>
        <li>You can disconnect at any time, which deletes the key from the server. You can also delete the key on Binance at any time.</li>
      </ul>

      <h4>6. Limits</h4>
      <p>
        For safety the server limits the size of each order, the number of orders per day and the leverage. These limits reduce
        risk but do not remove it.
      </p>

      <h4>7. No guarantee the service works</h4>
      <p>
        FlowRadar is provided "as is", without warranties. Data can be late, wrong or missing. Orders can fail, be delayed,
        partly fill or fill at a different price. Binance, the internet, the server or this software can stop working at any
        time, including while you have open positions. Always check your orders and positions on Binance itself.
      </p>

      <h4>8. Your responsibilities</h4>
      <ul>
        <li>You are at least 18 years old and allowed to use Binance and to trade crypto where you live.</li>
        <li>You follow Binance's own terms and the laws of your country, including reporting and paying taxes on your trading.</li>
        <li>You use only your own Binance account and your own key.</li>
      </ul>

      <h4>9. Limitation of liability</h4>
      <p>
        To the maximum extent allowed by law, the authors of FlowRadar and the operator of this server are not liable for any
        trading losses, lost profits, missed trades, liquidations, fees, or any other loss or damage arising from the use of this
        site, its data, its signals, its software or your API key.
      </p>

      <h4>10. Changes</h4>
      <p>
        These terms can change. When they do, you will be asked to accept the new version before connecting a real-money key again.
      </p>
    </div>
  );
}

/** Paid plans, free trial, license keys and refunds. */
function PlansTerms({ b }: { b: Billing | null }) {
  const days = b?.plans[0]?.days ?? 30;
  return (
    <div className="terms">
      <h4>1. What you buy</h4>
      <p>
        A plan (for example {b?.plans.map((p) => `${p.name} ${p.price.toFixed(2)} USDT`).join(" or ") || "Lite or Pro"}) gives you access to
        the data and software features listed on the Pricing page for {days} days. It is a software subscription, not
        investment advice, not a trading signal service and not a promise of profit. Plans do not renew by themselves: nothing
        is ever charged automatically.
      </p>
      <h4>2. Paying with USDT</h4>
      <ul>
        <li>You pay in USDT on the network you pick (Tron TRC20 or BNB Smart Chain BEP20), to the address shown at checkout.</li>
        <li>Send the <b>exact amount</b> shown, including the decimals. That is how your payment is recognised. Your plan starts automatically once the payment is confirmed on the blockchain, usually within a few minutes.</li>
        <li>Each checkout amount is valid for 1 hour. Network fees are paid by you. Sending the wrong coin or using the wrong network can lose the money, and blockchain payments cannot be reversed by us.</li>
        <li>If you paid but your plan did not start, email {b?.contact || SUPPORT_EMAIL} with the transaction link and we will check it by hand. Ask at the same address for a payment receipt.</li>
      </ul>
      <h4>Paying with UPI</h4>
      <p>Where available, choose UPI at checkout, pay the displayed rupee amount and submit the 12-digit UTR from your receipt. Access starts after the operator verifies the payment. If approval is pending, contact support before paying again.</p>
      <h4>3. Free trial</h4>
      <p>One free trial of {trialLength(b?.trial_days ?? 7)} per person (one per account and email when accounts are on), with every paid feature and no payment needed. It ends by itself; nothing is charged and nothing renews. Creating many trials is not allowed and may be blocked.</p>
      <h4>4. License key</h4>
      <ul>
        <li>After a trial or payment your browser stores a license key. Save it from the Pricing page: it is how you restore your plan on another device or after clearing the browser.</li>
        <li>The key is for your own use. Keys that are shared or resold can be disabled.</li>
      </ul>
      <h4>5. Refunds</h4>
      <p>
        Because access starts immediately, payments are generally not refundable. We refund (in USDT, to an address you give us)
        when you paid twice for the same plan, paid more than the amount shown, or when the service was unavailable for most of
        your paid period. For duplicate payments or overpayments, email us within 7 days of payment. For downtime, email us within 7 days after your paid period ends.
      </p>
      <h4>6. Changes and availability</h4>
      <p>Prices and features can change for future purchases; a plan you already paid for keeps what it included until it ends. The service may be unavailable at times (see the trading terms below).</p>
    </div>
  );
}

export function Privacy({ b }: { b: Billing | null }) {
  return (
    <div className="terms">
      <h4>What we store, and why</h4>
      <ul>
        <li><b>No account, no name, no email needed</b> for the free BTC and ETH dashboard. When accounts are enabled, sign in to start a trial or buy a plan.</li>
        <li><b>If you create an account</b>: your email address, a scrambled (hashed) copy of your password, when you signed up and signed in, the plans linked to it, and one record per signed-in device (with its IP address). Sign-in codes go to your email through our email provider (Brevo).</li>
        <li><b>License key</b>: kept in your own browser (local storage) so the site knows your plan.</li>
        <li><b>If you connect Telegram</b>: the number of your chat with our bot, your alert list and your daily summary choice, so alerts can reach you while the site is closed. Disconnecting deletes them. Messages pass through Telegram.</li>
        <li><b>Visitor count</b>: how many different people open the site each day, without cookies. A scrambled code made from the IP address and browser is kept for that day only; after that only the number stays.</li>
        <li>Optional webhook inboxes store up to 40 symbol events, receipt times, market snapshots and a license identifier in server memory for up to 24 hours. Remove the inbox from Alerts to erase it earlier.</li>
        <li><b>Your local journal, watchlist, lesson progress and whether you saw the tour</b>: kept only in your own browser.</li>
        <li><b>Binance API keys</b> (only if you connect one): the secret is stored <b>encrypted</b> on this server and used only to place the orders you confirm. Disconnecting deletes it. Keys that can withdraw money are refused.</li>
        <li><b>IP address</b>: used for a short time, in memory, to stop abuse (too many wrong passwords, too many free trials). It is not sold or shared.</li>
        <li><b>USDT payments</b> show the paying address, amount and time on a public blockchain.</li>
        <li>For UPI verification we record the transaction reference (UTR), plan, amount, time and review status, plus your account ID and email if signed in.</li>
        <li>No advertising trackers and no selling of data. Live market data comes from Binance's public feeds.</li>
      </ul>
      <p>We don't sell or share your data for advertising. It is stored with our server host (Amazon Web Services); sign-in emails go through Brevo.</p>
      <p><b>To delete your account</b>, sign in, open Your account and tap Delete my account, or email {b?.contact || SUPPORT_EMAIL} from the account's address (done within 7 days). If you used the free trial, we keep only a one-way scrambled code made from your email, so the trial can't be claimed twice. Without an account, disconnect your API key on the Trade page and clear this site's data in your browser. Full steps: <a href="/delete-account">Delete your FlowRadar account</a>.</p>
    </div>
  );
}

export default function Terms() {
  const b = useBilling();
  return (
    <div className="page">
      <div className="pagehead">
        <div>
          <h1>Terms, payments &amp; privacy</h1>
          <p>
            Questions, payments, refunds or receipts:{" "}
            <a href={`mailto:${b?.contact || SUPPORT_EMAIL}`}>{b?.contact || SUPPORT_EMAIL}</a>
          </p>
        </div>
      </div>
      <nav className="termsnav small"><a href="#plans" onClick={(e) => { e.preventDefault(); document.getElementById("plans")?.scrollIntoView({ behavior: "smooth" }); }}>Plans &amp; payments</a>
        <a href="#privacy" onClick={(e) => { e.preventDefault(); document.getElementById("privacy")?.scrollIntoView({ behavior: "smooth" }); }}>Privacy</a>
        <a href="#trading" onClick={(e) => { e.preventDefault(); document.getElementById("trading")?.scrollIntoView({ behavior: "smooth" }); }}>Real-money trading</a></nav>
      <section className="card" id="plans" style={{ maxWidth: 860, marginBottom: 14 }}>
        <h2 style={{ marginBottom: 6 }}>Paid plans, free trial &amp; refunds</h2>
        <PlansTerms b={b} />
      </section>
      <section className="card" id="privacy" style={{ maxWidth: 860, marginBottom: 14 }}>
        <h2 style={{ marginBottom: 6 }}>Privacy policy</h2>
        <Privacy b={b} />
      </section>
      <section className="card" id="trading" style={{ maxWidth: 860 }}>
        <h2 style={{ marginBottom: 6 }}>Real-money trading terms</h2>
        <TermsText />
      </section>
    </div>
  );
}
