/** The Android app (Capacitor) gives the page a few native plugins. Every helper here does nothing on the website. */
type Plugins = {
  App?: {
    getInfo(): Promise<{ version: string; build: string }>;
    addListener?(event: "backButton", cb: (e: { canGoBack: boolean }) => void): Promise<{ remove(): Promise<void> }> | { remove(): Promise<void> };
    exitApp?(): Promise<void>;
    minimizeApp?(): Promise<void>;
  };
  Haptics?: { impact(o: { style: "LIGHT" | "MEDIUM" | "HEAVY" }): Promise<void>; notification(o: { type: "SUCCESS" | "WARNING" | "ERROR" }): Promise<void> };
  SplashScreen?: { hide(o?: { fadeOutDuration?: number }): Promise<void> };
};
type Cap = { isNativePlatform?: () => boolean; Plugins?: Plugins };

const cap = (): Cap | undefined => (window as unknown as { Capacitor?: Cap }).Capacitor;
export const inApp = (): boolean => !!cap()?.isNativePlatform?.();
const plugins = (): Plugins => (inApp() ? cap()?.Plugins ?? {} : {});

/** A short tap you can feel (alerts). */
export function haptic(kind: "buy" | "sell" | "info" = "info"): void {
  const h = plugins().Haptics;
  if (!h) return;
  (kind === "info" ? h.impact({ style: "LIGHT" }) : h.notification({ type: kind === "buy" ? "SUCCESS" : "WARNING" })).catch(() => undefined);
}

/** Close the launch screen as soon as the page is ready (it closes by itself after 2.5 s anyway). */
export function hideSplash(): void {
  plugins().SplashScreen?.hide({ fadeOutDuration: 250 }).catch(() => undefined);
}

/** The installed app's version, e.g. "1.1.12" (null on the website). */
export async function appVersion(): Promise<string | null> {
  try { return (await plugins().App?.getInfo())?.version ?? null; } catch { return null; }
}

/** -1, 0 or 1, comparing "1.1.12" style versions part by part. */
export function compareVersions(a: string, b: string): number {
  const pa = a.split(".").map((x) => parseInt(x, 10) || 0), pb = b.split(".").map((x) => parseInt(x, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] ?? 0) - (pb[i] ?? 0);
    if (d) return d > 0 ? 1 : -1;
  }
  return 0;
}

/**
 * Android back button. Open sheets and menus register a handler that closes them (newest first); with none open,
 * back goes to the previous screen, and on the first screen it puts the app in the background like other apps.
 */
const backStack: (() => void)[] = [];
let backWired = false;

export function onBack(close: () => void): () => void {
  backStack.push(close);
  wireBack();
  return () => {
    const i = backStack.lastIndexOf(close);
    if (i >= 0) backStack.splice(i, 1);
  };
}

export function wireBack(): void {
  const app = plugins().App;
  if (backWired || !app?.addListener) return;
  backWired = true;
  Promise.resolve(app.addListener("backButton", ({ canGoBack }) => {
    const close = backStack.pop();
    if (close) return close();
    if (canGoBack && (location.hash || "#/") !== "#/") return history.back();
    (app.minimizeApp ?? app.exitApp)?.call(app)?.catch(() => undefined);
  })).catch(() => { backWired = false; });
}
