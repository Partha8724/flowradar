// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { type BoardRow, unrankedText } from "../components/BotArena";

const row = (status: BoardRow["status"], trades = 93) => ({ status, trades } as BoardRow);

describe("why a bot has no rank", () => {
  it("names luck, losses and warming up apart", () => {
    expect(unrankedText(row("unproven"), 20)).toBe("Not ranked: could be luck");
    expect(unrankedText(row("below_zero"), 20)).toBe("Not ranked: below zero");
    expect(unrankedText(row("warming", 7), 20)).toContain("7 of 20");
  });
});
