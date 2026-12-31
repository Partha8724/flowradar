// Every JSON-LD block on every public page: valid JSON-LD (expanded by a real JSON-LD processor, offline),
// the fields Google needs for its type, and FAQ answers that are exactly the questions shown on the page.
import { readFileSync } from "node:fs";
import jsonld from "jsonld";
import { describe, expect, it } from "vitest";
import { jsonld as pageLd, loadPages, parse, render } from "../../scripts/seo-pages.mjs";

const SCHEMA = { "@context": { "@vocab": "https://schema.org/" } };
const documentLoader = async (url) => {
  if (!/^https?:\/\/schema\.org\/?$/.test(url)) throw new Error(`unexpected context ${url}`);
  return { contextUrl: null, documentUrl: url, document: SCHEMA };
};
const NEED = {
  BreadcrumbList: ["itemListElement"],
  FAQPage: ["mainEntity"],
  Article: ["headline", "datePublished", "dateModified", "author"],
  ItemList: ["itemListElement"],
  WebApplication: ["name", "applicationCategory", "operatingSystem", "offers"],
};

async function valid(block) {
  const expanded = await jsonld.expand(block, { documentLoader, safe: true });
  expect(expanded.length).toBeGreaterThan(0);
  for (const k of NEED[block["@type"]] ?? []) expect(block[k], `${block["@type"]}.${k}`).toBeTruthy();
}

const pages = loadPages();

describe("public pages: structured data", () => {
  it.each(pages.map((p) => [p.path, p]))("%s", async (_, p) => {
    const blocks = pageLd(p, pages).filter((b) => b !== "__APP_LD__");
    const types = blocks.map((b) => b["@type"]);
    expect(types).toContain("BreadcrumbList");
    for (const b of blocks) await valid(JSON.parse(JSON.stringify(b)));
    // FAQPage = exactly the questions shown on the page, in the same order
    const shown = [...p.html.matchAll(/<h2 id="questions"[\s\S]*?(?=<h2 |$)/g)].flatMap((m) => [...m[0].matchAll(/<h3>(.*?)<\/h3>/g)].map((x) => x[1]));
    const faq = blocks.find((b) => b["@type"] === "FAQPage");
    if (shown.length) expect(faq.mainEntity.map((q) => q.name)).toEqual(shown.map((s) => s.replace(/&amp;/g, "&").replace(/&quot;/g, '"')));
    else expect(faq).toBeUndefined();
    for (const q of faq?.mainEntity ?? []) expect(q.acceptedAnswer.text.length).toBeGreaterThan(20);
    if (p.meta.kind === "guide") expect(types).toContain("Article");
    if (p.path === "/pricing") expect(pageLd(p, pages)).toContain("__APP_LD__"); // filled in by the server from the live plans
  });

  it("home: Organization, WebSite and FAQ are valid", async () => {
    const html = readFileSync(new URL("../../index.html", import.meta.url), "utf8");
    const blocks = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map((m) => m[1]).filter((t) => t !== "__APP_LD__");
    const graph = JSON.parse(blocks[0]);
    await valid(graph);
    const org = graph["@graph"].find((x) => x["@type"] === "Organization");
    expect(org.email).toBe("supportflowrader@gmail.com");
    expect(org.logo && org.url && org.name).toBeTruthy();
    expect(graph["@graph"].some((x) => x["@type"] === "WebSite")).toBe(true);
    const home = render(parse(readFileSync(new URL("../../seo/home.md", import.meta.url), "utf8")).body);
    expect(home.faq.length).toBeGreaterThanOrEqual(3);
  });

  it("keeps payment methods, deadlines and script-free contact links visible", () => {
    const page = (path) => pages.find((p) => p.path === path).html;
    for (const path of ["/terms", "/privacy", "/pricing"]) expect(page(path)).toContain("UPI");
    for (const path of ["/terms", "/pricing"]) {
      expect(page(path)).toContain("within 7 days of payment");
      expect(page(path)).toContain("within 7 days after your paid period ends");
    }
    for (const path of ["/terms", "/privacy"]) expect(page(path)).toContain('<!--email_off--><a href="mailto:');
  });

  it("titles and descriptions are short and unique", () => {
    expect(new Set(pages.map((p) => p.meta.title)).size).toBe(pages.length);
    expect(new Set(pages.map((p) => p.meta.description)).size).toBe(pages.length);
    for (const p of pages) {
      expect(p.meta.title.length, p.path).toBeLessThanOrEqual(60);
      expect(p.meta.description.length, p.path).toBeLessThanOrEqual(155);
    }
  });
});
