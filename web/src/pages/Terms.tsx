export const TERMS_VERSION = "2026-12-15"; // must match TERMS_VERSION in backend/flowradar/server.py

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

export default function Terms() {
  return (
    <div className="page">
      <div className="pagehead">
        <div>
          <h1>Terms &amp; Conditions</h1>
          <p>For connecting a real-money Binance API key and placing real orders.</p>
        </div>
      </div>
      <section className="card" style={{ maxWidth: 860 }}>
        <TermsText />
      </section>
    </div>
  );
}
