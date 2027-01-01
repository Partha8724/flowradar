// @vitest-environment jsdom
import {afterEach, expect, it, vi} from "vitest";
import {cleanup, fireEvent, render, screen} from "@testing-library/react";
import type {ScannerRow} from "../../types";
import Intelligence from "./Intelligence";

const row = {symbol:"BTCUSDT",base:"BTC",price:66543,chg24h:2,whale_buys:1,whale_sells:2,
  whale_buy_usd:310000,whale_sell_usd:420000,delta_usd:0,buy_usd:0,sell_usd:0,trades:0,book:{}} as unknown as ScannerRow;
const props = {rows:[row],market:"spot" as const,win:"5m" as const,now:30000,ts:30000,jump:vi.fn()};
afterEach(()=>{cleanup();localStorage.clear()});
it("does not fill an empty or stale feed with practice values",()=>{
  const {rerender}=render(<Intelligence {...props} rows={[]} />);
  expect(screen.getByText("No markets available.")).toBeTruthy();
  rerender(<Intelligence {...props} now={45000}/>);
  expect(screen.getByText(/Waiting for a fresh snapshot/)).toBeTruthy();
  expect(screen.queryByText("$310K")).toBeNull();
  expect(document.querySelector("canvas")).toBeNull();
});
it("keeps the scanner accessible and handles empty volume",()=>{
  render(<Intelligence {...props}/>);
  expect(screen.getByText(/No trades in this window/)).toBeTruthy();
  fireEvent.click(screen.getByText(/Open scanner/));
  expect(props.jump).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByRole("button",{name:"Pin market"}));
  expect(screen.getByRole("button",{name:"Unpin market"})).toBeTruthy();
});
it("captures a fixed, time-stamped brief only on request",()=>{
  const {rerender}=render(<Intelligence {...props}/>);
  fireEvent.click(screen.getByRole("button",{name:"Research desk"}));
  fireEvent.click(screen.getByText("Capture snapshot"));
  rerender(<Intelligence {...props} rows={[{...row,price:12345}]}/>);
  expect(screen.getByText(/Last price .USDT. 66543/).textContent).toContain("1970-01-01T00:00:30.000Z");
});
