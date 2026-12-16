import { useEffect, useState } from "react";
import { apiGet } from "../api";

interface AppInfo { url: string; version: string | null; size: number | null; sha256: string | null; signed: boolean | null; built: string | null }

const DOWNLOAD = "https://github.com/Partha8724/flowradar/releases/download/android-latest/FlowRadar.apk";
const mb = (n: number) => `${(n / 1_048_576).toFixed(1)} MB`;

/** #/app: the one official place to download the Android app, with version, size and SHA-256. */
export default function AppDownload() {
  const [a, setA] = useState<AppInfo | null | "error">(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => { apiGet<AppInfo>("/api/app").then(setA).catch(() => setA("error")); }, []);
  const info = a && a !== "error" ? a : null;
  const label = ["Download FlowRadar.apk", [info?.version && `v${info.version}`, info?.size && mb(info.size)].filter(Boolean).join(", ")].filter(Boolean).join(" ");
  return (
    <div className="page appdl">
      <div className="pagehead">
        <div>
          <h1>Android app</h1>
          <p>The FlowRadar app for Android phones: the same live site, in its own app.</p>
        </div>
      </div>
      <section className="card appcard">
        <a className="btn-white" href={info?.url || DOWNLOAD} rel="noreferrer">{a === null ? "Download FlowRadar.apk" : label}</a>
        <p className="appwarn"><b>Only download the app from this page. We never send the app by message.</b></p>
        <dl className="appfacts">
          <div><dt>Version</dt><dd>{a === null ? "Loading" : info?.version ?? "Not published yet"}</dd></div>
          <div><dt>Size</dt><dd>{a === null ? "Loading" : info?.size ? mb(info.size) : "Not known yet"}</dd></div>
          <div><dt>Signed with the FlowRadar release key</dt><dd>{a === null ? "Loading" : info?.signed === true ? "Yes" : info?.signed === false ? "Not yet (test build)" : "Not known yet"}</dd></div>
        </dl>
        <div className="appsha">
          <span className="small muted">SHA-256 checksum</span>
          {info?.sha256 ? (
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <code>{info.sha256}</code>
              <button className="small" onClick={() => { navigator.clipboard?.writeText(info.sha256 as string); setCopied(true); window.setTimeout(() => setCopied(false), 1500); }}>{copied ? "Copied" : "Copy"}</button>
            </div>
          ) : <p className="small muted">{a === null ? "Loading" : "The checksum appears here with the next published build."}</p>}
        </div>
      </section>
      <div className="terms">
        <h4>Check the file is ours</h4>
        <p>The checksum of your downloaded file must match the one above exactly. On a computer: <code>sha256sum FlowRadar.apk</code> (Linux),
          {" "}<code>shasum -a 256 FlowRadar.apk</code> (Mac) or <code>certutil -hashfile FlowRadar.apk SHA256</code> (Windows).</p>
        <h4>Install</h4>
        <p>Open the downloaded file on your phone and allow "Install unknown apps" for your browser if Android asks.</p>
      </div>
    </div>
  );
}
