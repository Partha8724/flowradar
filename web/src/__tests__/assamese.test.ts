// @vitest-environment jsdom
import {describe,expect,it} from "vitest";
import {language,translate} from "../assamese";

describe("Assamese market language",()=>{
  it("distinguishes direction and preserves symbols and other languages",()=>{
    expect(translate("অসমীয়া","Upward pressure")).toBe("দাম বঢ়াৰ চাপ");
    expect(translate("অসমীয়া","Downward pressure")).toBe("দাম কমাৰ চাপ");
    expect(translate("অসমীয়া","BTCUSDT")).toBe("BTCUSDT");
    expect(translate("বাংলা","Support")).toBe("Support");
  });
  it("saves the preference locally",()=>{
    language("অসমীয়া");
    expect(localStorage.getItem("fr.study.language")).toBe("অসমীয়া");
    language("English");
  });
});
