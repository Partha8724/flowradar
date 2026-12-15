import { useEffect, useState } from "react";
import { useLive } from "./store";
import Scanner from "./pages/Scanner";
import Coin from "./pages/Coin";
import Whales from "./pages/Whales";
import Metals from "./pages/Metals";
import Today from "./pages/Today";
import Login from "./pages/Login";
import Account from "./pages/Account";
import { apiUrl, live } from "./store";
import { getToken } from "./api";
import { AlertBell, Toasts } from "./components/AlertCenter";
import type { Market } from "./types";

function useHash(): string {
  const [h, setH] = useState(location.hash || "#/");
  useEffect(() => {
    const on = () => setH(location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return h;
}

function StatusDot() {
  const status = useLive((s) => s.status);
  const label = status === "live" ? "Live" : status === "connecting" ? "Connecting" : "Offline — reconnecting";
  return (
    <span className={`status status-${status}`} title="Connection to the FlowRadar server">
      <i /> {label}
    </span>
  );
}

function ProblemBanner() {
  const problem = useLive((s) => s.problem);
  if (!problem) return null;
  return (
    <div className="problembanner">
      <b>No live data: the server can't load data from Binance.</b> {problem}
      <div className="small">It retries every 30 seconds. Check <a href="/api/health" target="_blank" rel="noreferrer">/api/health</a> for details.</div>
    </div>
  );
}

function LogoutButton() {
  const [has, setHas] = useState(!!getToken());
  useEffect(() => {
    const on = () => setHas(!!getToken());
    window.addEventListener("fr-login", on);
    window.addEventListener("fr-logout", on);
    return () => {
      window.removeEventListener("fr-login", on);
      window.removeEventListener("fr-logout", on);
    };
  }, []);
  void apiUrl;
  if (!has) return null;
  return <button className="small" onClick={() => live.logout()} title="Log out">Log out</button>;
}

export default function App() {
  const hash = useHash();
  const auth = useLive((s) => s.auth);
  const parts = hash.replace(/^#\/?/, "").split("/");
  let page: JSX.Element;
  let active = "scanner";
  if (parts[0] === "coin" && parts[1] && parts[2]) {
    page = <Coin key={hash} market={parts[1] as Market} symbol={parts[2].toUpperCase()} />;
    active = "";
  } else if (parts[0] === "account") {
    page = <Account />;
    active = "account";
  } else if (parts[0] === "today") {
    page = <Today />;
    active = "today";
  } else if (parts[0] === "whales") {
    page = <Whales />;
    active = "whales";
  } else if (parts[0] === "metals" || parts[0] === "forex") {
    page = <Metals />;
    active = "metals";
  } else {
    page = <Scanner />;
  }
  if (auth === "needed") return <Login />;
  return (
    <div className="app">
      <header className="topbar">
        <a className="brand" href="#/">
          <img src="/icon.svg" alt="" width={26} height={26} />
          <span>FlowRadar</span>
        </a>
        <nav>
          <a className={active === "today" ? "on" : ""} href="#/today">Today</a>
          <a className={active === "scanner" ? "on" : ""} href="#/">Scanner</a>
          <a className={active === "whales" ? "on" : ""} href="#/whales">Whales</a>
          <a className={active === "metals" ? "on" : ""} href="#/forex">Forex</a>
          <a className={active === "account" ? "on" : ""} href="#/account">Trade</a>
        </nav>
        <AlertBell />
        <StatusDot />
        <LogoutButton />
      </header>
      <ProblemBanner />
      <main>{page}</main>
      <Toasts />
      <footer className="foot">
        Live data from Binance public market feeds and your MT5 broker. Order flow shows what traders did, not what they will do — not financial advice.
      </footer>
    </div>
  );
}
