import { useState } from "react";
import { avatarColor } from "./Flash";
import { COIN_ICONS } from "../coinIcons.gen";

// logos that failed to load once are not requested again (should not happen: we only ask for logos we ship)
const missing = new Set<string>();

/** Strip Binance unit prefixes: 1000PEPE -> PEPE, 1000000MOG -> MOG, 1MBABYDOGE -> BABYDOGE. */
export function logoSymbol(base: string): string {
  return base.toUpperCase().replace(/^(1000000|100000|10000|1000|1M)(?=[A-Z])/, "");
}

/** Real coin logo (served by FlowRadar itself), with a lettered badge when a coin has no logo. */
export default function CoinIcon({ base, size = 28 }: { base: string; size?: number }) {
  const sym = logoSymbol(base);
  const [failed, setFailed] = useState(!COIN_ICONS.has(sym) || missing.has(sym));
  const style = { width: size, height: size, fontSize: Math.max(8, size * 0.36) };
  if (failed) {
    return (
      <span className="ava" style={{ ...style, background: avatarColor(sym) }} aria-hidden>
        {sym.slice(0, 2)}
      </span>
    );
  }
  return (
    <img
      className="coinlogo"
      src={`/coins/${sym}.svg`}
      alt=""
      width={size}
      height={size}
      loading="lazy"
      decoding="async"
      onError={() => {
        missing.add(sym);
        setFailed(true);
      }}
    />
  );
}

const CURRENCY_FLAG: Record<string, string> = {
  USD: "us", EUR: "eu", GBP: "gb", JPY: "jp", CHF: "ch", AUD: "au", CAD: "ca", NZD: "nz", INR: "in", CNH: "cn", CNY: "cn",
  SGD: "sg", HKD: "hk", ZAR: "za", MXN: "mx", TRY: "tr", SEK: "se", NOK: "no", DKK: "dk", PLN: "pl", HUF: "hu", CZK: "cz",
  THB: "th", KRW: "kr", BRL: "br", RUB: "ru", AED: "ae", SAR: "sa", ILS: "il",
};

/** Icon for an MT5 symbol: gold/silver coin, two overlapping flags for a forex pair, or a badge. */
export function FxIcon({ symbol, size = 28 }: { symbol: string; size?: number }) {
  const s = symbol.toUpperCase().replace(/[^A-Z]/g, "");
  if (s.startsWith("XAU") || s.startsWith("GOLD")) return <CoinIcon base="XAU" size={size} />;
  if (s.startsWith("XAG") || s.startsWith("SILVER")) return <CoinIcon base="XAG" size={size} />;
  const a = CURRENCY_FLAG[s.slice(0, 3)], b = CURRENCY_FLAG[s.slice(3, 6)];
  if (a && b) {
    const f = Math.round(size * 0.72);
    return (
      <span className="fxflags" style={{ width: size, height: size }} aria-hidden>
        <img src={`/flags/${a}.svg`} alt="" width={f} height={f} />
        <img src={`/flags/${b}.svg`} alt="" width={f} height={f} />
      </span>
    );
  }
  return (
    <span className="ava" style={{ width: size, height: size, fontSize: size * 0.34, background: avatarColor(s) }} aria-hidden>
      {s.slice(0, 3)}
    </span>
  );
}
