import { tok } from "./theme";

// Read after the shared palette has loaded. Keep per-chart scale, price precision
// and attribution settings with the individual chart.
export function candleInk() {
  return {
    upColor: tok("candle-up"), downColor: tok("candle-down"),
    borderVisible: false, wickUpColor: tok("wick-up"), wickDownColor: tok("wick-down"),
  };
}

export const axisType = {
  textColor: "#b9c1cb", fontSize: 12,
  fontFamily: '"Inter Variable", system-ui, sans-serif',
};

export const chartGrid = {
  vertLines: { color: "rgba(190,205,224,0.042)" },
  horzLines: { color: "rgba(190,205,224,0.084)" },
};
