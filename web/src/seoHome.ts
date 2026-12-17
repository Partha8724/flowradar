/** The home page's crawlable text (put inside #root at build time by scripts/seo-pages.mjs).
 * Taken out before React starts, then shown again below the scanner by <SeoHome />, so visitors and
 * search engines that run JavaScript still see it. Inside the app its H1 becomes an H2 (the scanner has the H1). */
let node: HTMLElement | null = null;

export function takeSeoHome(): void {
  const el = document.getElementById("seo-home");
  if (!el) return;
  el.remove();
  const h1 = el.querySelector("h1");
  if (h1) {
    const h2 = document.createElement("h2");
    h2.className = "seo-title";
    h2.append(...Array.from(h1.childNodes));
    h1.replaceWith(h2);
  }
  el.querySelector(".cta")?.closest("p")?.remove(); // "Open the live scanner": already on it
  node = el;
}

export function seoHomeNode(): HTMLElement | null {
  return node;
}
