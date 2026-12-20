import { Icon } from "./Icon";

/** Plain, true statements about how FlowRadar handles data and money - shown on the home page and Pricing. */
export default function TrustStrip() {
  const items: [string, string, string][] = [
    ["flow", "Straight from Binance", "Every number comes from Binance's public live feeds."],
    ["lock", "Your keys stay locked", "Stored encrypted. Keys that can withdraw are refused."],
    ["coins", "Pay by UPI or USDT, no card", "UPI in rupees or USDT on-chain. Nothing renews by itself."],
    ["trophy", "Bots tested in public", "Paper trades on the live market, losses included."],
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
