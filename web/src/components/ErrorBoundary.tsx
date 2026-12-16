import { Component, type ErrorInfo, type ReactNode } from "react";
import { apiUrl } from "../store";

/** One broken widget or page never blanks the whole app: it shows "Something went wrong" + Reload instead. */
export default class ErrorBoundary extends Component<{ children: ReactNode; label?: string }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    try {
      fetch(apiUrl("/api/clientlog"), {
        method: "POST", headers: { "Content-Type": "application/json" }, keepalive: true,
        body: JSON.stringify({ kind: "render", message: String(error?.message ?? error).slice(0, 300), where: (info.componentStack ?? "").split("\n").slice(1, 3).join(" ").slice(0, 200), page: location.hash.slice(0, 80) }),
      }).catch(() => undefined);
    } catch {
      /* ignore */
    }
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page">
        <div className="card errorbox" role="alert">
          <h2>Something went wrong</h2>
          <p className="muted small">This {this.props.label ?? "page"} hit an error. The rest of FlowRadar still works.</p>
          <div className="row" style={{ gap: 10 }}>
            <button className="primary" style={{ width: "auto" }} onClick={() => location.reload()}>Reload</button>
            <a className="linkbtn ghost" href="#/" onClick={() => this.setState({ error: null })}>Go to the scanner</a>
          </div>
        </div>
      </div>
    );
  }
}
