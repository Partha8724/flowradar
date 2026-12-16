import { Icon } from "./Icon";

/** Plain, true statements about how FlowRadar handles data and money - shown on the home page and Pricing. */
export default function TrustStrip() {
  const items: [string, string, string][] = [
    ["flow", "Straight from Binance", "Every number comes from Binance's public live feeds, second by second."],
    ["lock", "Your keys stay locked", "API keys are stored encrypted. Keys that can withdraw money are refused."],
    ["coins", "Pay on-chain, no card", "Plans are paid in USDT. Nothing renews or charges by itself."],
    ["trophy", "Bots tested in public", "Every bot trades the live market with paper money. Results are shown, wins and losses."],
  ];
  return (
    <section className="truststrip" aria-label="Why you can trust FlowRadar">
      {items.map(([icon, title, text]) => (
        <div key={title} className="trustitem">
          <span className="trustico"><Icon name={icon} size={18} /></span>
          <div>
            <b>{title}</b>
            <p>{text}</p>
          </div>
        </div>
      ))}
    </section>
  );
}
