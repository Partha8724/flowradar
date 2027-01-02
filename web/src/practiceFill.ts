import { closeAll, orderProblem, trade, type Paper } from "./replay";
import type { Market, Trade } from "./types";

export function freshPrint(tick: Trade | undefined, now: number) {
  return !!tick && Number.isFinite(tick[1]) && tick[1] > 0 &&
    tick[0] <= now && now - tick[0] <= 10000;
}

export function paperFill(account: Paper, market: Market, action: "buy"|"sell"|"close",
  amount: number, tick: Trade | undefined, now: number) {
  if (!tick || !freshPrint(tick, now)) throw Error("Wait for a fresh trade.");
  const closing = action === "close";
  if (closing !== !!account.pos) throw Error("Check your current position.");
  const sell = closing ? account.pos?.side === "long" : action === "sell";
  const px = tick[1] * (sell ? 0.9995 : 1.0005);
  const time = Math.floor(tick[0] / 1000);
  if (closing) return closeAll(account, px, time);
  if (market === "spot" && sell) throw Error("Spot practice is long only.");
  if (!Number.isFinite(amount) || amount < 1 || amount > account.cash)
    throw Error("Choose a size from 1 USDT up to your paper balance.");
  const problem = orderProblem(account, action, amount, px);
  if (problem) throw Error(problem);
  return trade(account, action, amount, px, time);
}
