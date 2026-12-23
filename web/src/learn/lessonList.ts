import { path, type Bar, type Drawing } from "./Draw";

/**
 * The lessons: one idea per step, one drawing per idea, then a short quiz.
 * `free` lessons need no plan (candles, support / resistance and staying safe).
 */
export interface Step { t: string; d?: Drawing; tool?: "candle" | "risk" }
export interface Quiz { q: string; d?: Drawing; opts: string[]; a: number; why: string }
export interface Lesson { id: string; free: boolean; title: string; goal: string; steps: Step[]; quiz: Quiz[]; chart?: string }

const UP = "Up", DOWN = "Down", NOT_SURE = "No one knows";

const upTrend = path([20, 27, 24, 33, 30, 40, 36, 47, 43, 54, 50, 61]);
const downTrend = path([80, 72, 76, 66, 70, 59, 63, 52, 56, 45, 49, 38]);
const sideways = path([50, 57, 52, 44, 49, 58, 53, 45, 50, 57, 51, 46]);
const bounce = path([62, 54, 45, 38, 47, 56, 50, 41, 38, 48, 58, 52, 42, 39, 49, 60]);
const reject = path([40, 49, 58, 64, 55, 46, 52, 61, 64, 54, 45, 51, 60, 63, 53, 43]);
const breakout = path([40, 49, 58, 63, 54, 47, 55, 63, 56, 60, 70, 78, 74, 68, 76, 86]);
const obUp: Bar[] = [...path([46, 50, 47, 51, 48, 52, 49, 48]), [48, 49, 42, 43], [43, 57, 42.5, 56], [56, 68, 55, 67], [67, 73, 65, 71], [71, 72, 63, 64], [64, 65, 54, 55], [55, 56, 46, 47.5], [47.5, 58, 45, 57], [57, 68, 56, 66], [66, 76, 65, 74]];
const fakeOut = path([44, 52, 47, 58, 54, 60, 57, 66, 69, 60, 52, 45]);
const fall: Bar[] = path([78, 71, 65, 60, 53, 47]);
const rise: Bar[] = path([28, 35, 41, 46, 53, 59]);
const hammer: Bar[] = [...fall, [46, 48.5, 30, 47.5], [47.5, 57, 47, 56], [56, 63, 55, 62]];
const star: Bar[] = [...rise, [60, 77, 58, 58.8], [58.8, 59.5, 49, 50], [50, 51, 43, 44]];
const engulf: Bar[] = [...fall, [47, 48, 42, 43], [42.5, 55, 41.5, 54], [54, 61, 53, 60]];
const doji: Bar[] = [...rise, [59, 67, 51, 59.4]];
const demand = [...path([48, 45, 47, 45.5, 47]), ...path([47, 58, 69, 76, 72, 66, 58, 49], 1.5), ...path([49, 57, 66, 74])];
const supply = [...path([52, 55, 53, 54.5, 53]), ...path([53, 42, 31, 24, 28, 35, 43, 51], 1.5), ...path([51, 43, 34, 26])];
const gapBars: Bar[] = [...path([30, 33, 31, 34]), [34, 36, 33, 35], [35, 58, 34.5, 57], [57, 63, 48, 61], [61, 66, 59, 64], [64, 65, 55, 56], [56, 57, 43, 45], [45, 55, 44, 54], [54, 66, 53, 65]];
const maBars = path([26, 30, 28, 34, 38, 35, 41, 46, 43, 48, 54, 51, 47, 52, 58, 64, 60, 66]);
const crossBars = path([62, 58, 54, 49, 46, 42, 39, 41, 40, 45, 51, 56, 62, 60, 66, 71]);
const hot = path([30, 33, 36, 40, 45, 51, 58, 66, 75, 84, 80, 72, 67]);
const cold = path([80, 77, 73, 68, 62, 55, 47, 38, 30, 34, 42, 48]);
const hunt: Bar[] = [...path([60, 52, 44, 40, 49, 57, 50, 43, 40, 48, 55, 47, 42]), [42, 46, 30, 45], [45, 57, 44, 56], [56, 67, 55, 66]];

export const LESSONS: Lesson[] = [
  {
    id: "candle", free: true, chart: "patterns",
    title: "What is a candle?",
    goal: "Read one candle in two seconds",
    steps: [
      { t: "A candle shows what the price did in a set time, such as one hour. Try it: push the price up and down.", tool: "candle" },
      { t: "The thick part is the body: from the opening price to the closing price. Green closed higher. Red closed lower.", d: { bars: [[30, 74, 24, 68], [68, 74, 26, 32]] } },
      { t: "The thin lines are wicks. They show how far the price went before it was pushed back.", d: { bars: [[50, 54, 18, 53], [52, 88, 48, 49]], marks: [{ i: 0, side: "up", label: "Pushed back up" }, { i: 1, side: "down", label: "Pushed back down" }] } },
    ],
    quiz: [
      { q: "Who won this candle?", d: { bars: [[25, 80, 20, 75]] }, opts: ["Buyers", "Sellers"], a: 0, why: "It is green: the price closed above where it opened." },
      { q: "What does the long lower wick tell you?", d: { bars: [[60, 64, 15, 62]] }, opts: ["The price fell, then buyers brought it back", "The price never moved"], a: 0, why: "The wick marks where the price went, the body where it ended." },
    ],
  },
  {
    id: "trend", free: true, chart: "patterns",
    title: "Up, down or sideways",
    goal: "See the direction before anything else",
    steps: [
      { t: "In an uptrend each low is higher than the last one. Buyers step in earlier every time.", d: { bars: upTrend, marks: [{ i: 1, side: "up", label: "Low" }, { i: 5, side: "up", label: "Higher low" }, { i: 9, side: "up", label: "Higher again" }] } },
      { t: "In a downtrend each high is lower than the last one. Sellers step in earlier every time.", d: { bars: downTrend, marks: [{ i: 1, side: "down", label: "High" }, { i: 5, side: "down", label: "Lower high" }, { i: 9, side: "down", label: "Lower again" }] } },
      { t: "Sideways means nobody is winning. Many beginners lose money by trading here just to do something.", d: { bars: sideways } },
    ],
    quiz: [
      { q: "Which way is this going?", d: { bars: downTrend }, opts: ["Uptrend", "Downtrend", "Sideways"], a: 1, why: "The highs keep getting lower." },
      { q: "The market goes sideways. What is a good choice?", d: { bars: sideways }, opts: ["Trade more to win faster", "Waiting is fine"], a: 1, why: "Not trading is also a decision, and it costs nothing." },
    ],
  },
  {
    id: "levels", free: true, chart: "levels",
    title: "Support and resistance",
    goal: "Find the floor and the ceiling",
    steps: [
      { t: "Support is like a floor: a price where buyers came in before and the coin bounced.", d: { bars: bounce, lines: [{ p: 37, label: "Support", kind: "up" }] } },
      { t: "Resistance is like a ceiling: a price where sellers came in before and the coin turned down.", d: { bars: reject, lines: [{ p: 65, label: "Resistance", kind: "down" }] } },
      { t: "When the ceiling breaks, it often becomes the new floor. Old resistance turns into support.", d: { bars: breakout, lines: [{ p: 65, label: "Now support", kind: "warn" }] } },
    ],
    quiz: [
      { q: "What is the line under these candles?", d: { bars: bounce, lines: [{ p: 37, label: "?", kind: "info" }] }, opts: ["Support", "Resistance"], a: 0, why: "The price bounced up from it three times." },
      { q: "The price is at support. Will it go up?", opts: ["Yes, always", "Maybe: support can break"], a: 1, why: "A level is a place to watch, not a promise." },
    ],
  },
  {
    id: "volume", free: true, chart: "levels",
    title: "Volume: how strong is the move?",
    goal: "See if real money is behind a move",
    steps: [
      { t: "The bars below the candles are volume: how much was traded in that candle. Tall bar, a lot of money. Short bar, only a little.", d: { bars: upTrend, vol: [42, 28, 48, 30, 55, 34, 62, 36, 70, 40, 82] } },
      { t: "A breakout with high volume is often stronger: a lot of money is behind the new price.", d: { bars: breakout, vol: [34, 36, 38, 30, 26, 32, 36, 28, 40, 94, 84, 44, 36, 58, 64], lines: [{ p: 65, label: "Old ceiling", kind: "warn" }], focus: [9, 10] } },
      { t: "A move with low volume is often weaker. Little money is behind it, so it can turn back.", d: { bars: fakeOut, vol: [46, 40, 48, 38, 44, 36, 20, 14, 52, 58, 50], lines: [{ p: 65, label: "Ceiling", kind: "warn" }], focus: [6, 7] } },
      { t: "On our live chart, each support and zone shows how many trades and how much money are inside it right now.", d: { bars: bounce, vol: [44, 50, 62, 88, 56, 42, 46, 60, 92, 54, 40, 46, 58, 84, 52], lines: [{ p: 38, label: "Support", kind: "up" }], focus: [3, 8, 13] } },
    ],
    quiz: [
      { q: "The price breaks the ceiling, but volume is very low. What do you think?", d: { bars: fakeOut.slice(0, 8), vol: [46, 40, 48, 38, 44, 36, 20, 14], lines: [{ p: 65, label: "Ceiling", kind: "warn" }] }, opts: ["Strong, buy at once", "Weak, be careful"], a: 1, why: "Little money is behind the move, so it can turn back." },
      { q: "100 trades happened at support. Does that mean 100 people?", opts: ["Yes", "No, one person can make many trades"], a: 1, why: "Exchanges show trades, not people." },
    ],
  },
  {
    id: "turns", free: true, chart: "patterns",
    title: "Candles that hint at a turn",
    goal: "Spot a hammer, a shooting star and an engulfing",
    steps: [
      { t: "Hammer: after a fall, sellers push down hard but buyers bring the price back. The fall may be tiring.", d: { bars: hammer, focus: [5], marks: [{ i: 5, side: "up", label: "Hammer" }] } },
      { t: "Shooting star: the opposite. After a rise, buyers push up but sellers throw the price back down.", d: { bars: star, focus: [5], marks: [{ i: 5, side: "down", label: "Shooting star" }] } },
      { t: "Bullish engulfing: a big green candle covers the whole red one before it. Buyers took over.", d: { bars: engulf, focus: [5, 6], marks: [{ i: 6, side: "up", label: "Engulfing" }] } },
      { t: "Doji: open and close are almost equal. Nobody won, so wait for the next candle.", d: { bars: doji, focus: [5], marks: [{ i: 5, side: "down", label: "Doji" }] } },
    ],
    quiz: [
      { q: "Which candle is highlighted?", d: { bars: hammer.slice(0, 6), focus: [5] }, opts: ["Hammer", "Shooting star", "Doji"], a: 0, why: "Small body on top, long wick below, after a fall." },
      { q: "And this one?", d: { bars: star.slice(0, 6), focus: [5] }, opts: ["Hammer", "Shooting star", "Engulfing"], a: 1, why: "Long wick on top, after a rise." },
      { q: "You see a hammer. What happens next?", opts: [UP, DOWN, NOT_SURE], a: 2, why: "It is a hint. On the live chart you can see how often each pattern was right before: many are close to a coin flip." },
    ],
  },
  {
    id: "safe", free: true,
    title: "Stay in the game",
    goal: "Lose small, so you can keep learning",
    steps: [
      { t: "Everyone loses trades. What matters is how much each loss costs. Move the slider.", tool: "risk" },
      { t: "A stop-loss closes your trade at a price you chose before. Put it where your idea is proven wrong, such as below support.", d: { bars: bounce, lines: [{ p: 49, label: "Buy", kind: "info" }, { p: 37, label: "Support", kind: "up" }, { p: 31, label: "Stop-loss", kind: "down" }] } },
      { t: "Leverage makes losses bigger too. At 10x, a move of about 10% against you can take all the money in that trade.", d: { bars: path([60, 62, 59, 61, 57, 54, 55, 50]), lines: [{ p: 60, label: "Buy at 10x", kind: "info" }, { p: 54, label: "Closed: -10%", kind: "down" }] } },
    ],
    quiz: [
      { q: "When do you choose your stop-loss?", opts: ["Before the trade", "When it starts to hurt"], a: 0, why: "Before the trade you think clearly. Inside it, you hope." },
      { q: "Someone promises 'guaranteed profit'. What is it?", opts: ["A great chance", "A warning sign of a scam"], a: 1, why: "Nobody can guarantee profit in trading." },
    ],
  },
  {
    id: "zones", free: false, chart: "zones",
    title: "Demand and supply zones",
    goal: "Find where big orders may still wait",
    steps: [
      { t: "Demand zone: a quiet area right before a strong rise. Some buy orders may still be waiting there.", d: { bars: demand, zones: [{ lo: 43, hi: 49.5, from: 0, label: "Demand", kind: "up" }] } },
      { t: "Supply zone: a quiet area right before a strong fall. Some sell orders may still be waiting there.", d: { bars: supply, zones: [{ lo: 50.5, hi: 57, from: 0, label: "Supply", kind: "down" }] } },
    ],
    quiz: [
      { q: "What is this zone?", d: { bars: demand.slice(0, 8), zones: [{ lo: 43, hi: 49.5, from: 0, label: "?", kind: "info" }] }, opts: ["Demand", "Supply"], a: 0, why: "The price rose strongly from it." },
    ],
  },
  {
    id: "blocks", free: false, chart: "blocks",
    title: "Order blocks",
    goal: "Find the last candle before a big move",
    steps: [
      { t: "An order block is the last red candle before a strong rise that breaks the old high. Big players may have bought there.", d: { bars: obUp.slice(0, 11), zones: [{ lo: 42, hi: 49, from: 7, label: "Order block", kind: "up" }], focus: [7, 8, 9, 10] } },
      { t: "When the price comes back to the block, many traders watch it. Some buy there, with a stop-loss just below the block.", d: { bars: obUp, zones: [{ lo: 42, hi: 49, from: 7, label: "Order block", kind: "up" }], lines: [{ p: 39.5, label: "Stop-loss", kind: "down" }], focus: [13, 14, 15] } },
      { t: "Open Live Zones and pick Order blocks. You see the real buys and sells inside the block while the price is there.", d: { bars: obUp, zones: [{ lo: 42, hi: 49, from: 7, label: "Live here", kind: "up" }] } },
    ],
    quiz: [
      { q: "Which candle makes a buy order block?", opts: ["The last red candle before a strong rise", "The tallest green candle"], a: 0, why: "It is the last selling before buyers took over." },
      { q: "The price closes below the block. What now?", opts: ["Buy more", "The block is broken, the idea was wrong"], a: 1, why: "That is why the stop-loss sits just below it." },
    ],
  },
  {
    id: "gaps", free: false, chart: "gaps",
    title: "Fair value gaps",
    goal: "See the prices the market skipped",
    steps: [
      { t: "When the price jumps fast, it leaves a gap: prices where almost nobody traded.", d: { bars: gapBars.slice(0, 7), zones: [{ lo: 36, hi: 48, from: 4, label: "Gap", kind: "warn" }] } },
      { t: "The price often comes back to fill the gap before it goes on. Often is not always.", d: { bars: gapBars, zones: [{ lo: 36, hi: 48, from: 4, label: "Filled here", kind: "warn" }], focus: [3, 4, 5, 8] } },
    ],
    quiz: [
      { q: "What makes a gap?", opts: ["A fast move that skips prices", "A quiet day"], a: 0, why: "The faster the move, the fewer trades at the prices in between." },
    ],
  },
  {
    id: "averages", free: false, chart: "averages",
    title: "Moving averages: SMA and EMA",
    goal: "Smooth out the noise",
    steps: [
      { t: "A moving average is the average price of the last candles, drawn as a line. Price above it leans up, below it leans down.", d: { bars: maBars, ma: [{ n: 5, kind: "info", label: "Average" }] } },
      { t: "SMA counts every candle the same. EMA counts new candles more, so it turns faster.", d: { bars: maBars, ma: [{ n: 3, kind: "info", label: "Fast" }, { n: 8, kind: "warn", label: "Slow" }] } },
      { t: "When the fast line crosses above the slow line, momentum is turning up. The cross always comes after the move has started.", d: { bars: crossBars, ma: [{ n: 3, kind: "info", label: "Fast" }, { n: 7, kind: "warn", label: "Slow" }] } },
    ],
    quiz: [
      { q: "Which one turns faster?", opts: ["EMA", "SMA"], a: 0, why: "EMA gives new candles more weight." },
      { q: "Does a cross tell you the future?", opts: ["Yes", "No, it confirms a move that already began"], a: 1, why: "Averages are made of past prices." },
    ],
  },
  {
    id: "rsi", free: false, chart: "rsi",
    title: "RSI: is the move tired?",
    goal: "Read the 0 to 100 speed gauge",
    steps: [
      { t: "RSI goes from 0 to 100. Above 70 the price rose fast (overbought). It may need a rest.", d: { bars: hot, rsi: true } },
      { t: "Below 30 the price fell fast (oversold). A bounce is possible, but a strong fall can stay there for long.", d: { bars: cold, rsi: true } },
    ],
    quiz: [
      { q: "RSI is 78. What does it mean?", opts: ["Sell now, it must fall", "The rise was fast and may slow down"], a: 1, why: "In strong trends RSI can stay above 70 for a long time." },
    ],
  },
  {
    id: "liquidity", free: false, chart: "liquidity",
    title: "Liquidity and stop hunts",
    goal: "Know why the price dips, then turns",
    steps: [
      { t: "Many traders put their stop-loss just below the same obvious low. All those waiting orders are called liquidity.", d: { bars: hunt.slice(0, 12), lines: [{ p: 38, label: "Obvious low", kind: "up" }], zones: [{ lo: 31, hi: 37, from: 0, label: "Stops wait", kind: "liq" }] } },
      { t: "Sometimes the price dips through that low, triggers the stops, and turns back up. This is called a stop hunt.", d: { bars: hunt, focus: [12, 13, 14], zones: [{ lo: 31, hi: 37, from: 0, label: "Stops taken", kind: "liq" }], marks: [{ i: 12, side: "up", label: "Stop hunt" }] } },
      { t: "On our live chart, brighter bands mean more orders probably wait there. It is an estimate: nobody can see all stops.", d: { bars: hunt.slice(0, 12), zones: [{ lo: 31, hi: 37, from: 0, label: "Bright band", kind: "liq" }, { lo: 63, hi: 67, from: 0, label: "Dim band", kind: "liq" }] } },
    ],
    quiz: [
      { q: "Where do many stop-losses wait?", opts: ["Just beyond obvious highs and lows", "In random places"], a: 0, why: "Most people look at the same highs and lows." },
    ],
  },
  {
    id: "together", free: false, chart: "all",
    title: "Put it together",
    goal: "A simple check before any trade",
    steps: [
      { t: "One hint is weak. Look for two or three that agree: here an uptrend, support and a hammer.", d: { bars: [...path([30, 38, 46, 54, 62, 57, 51]), [51, 52, 41, 51.5], ...path([51.5, 59, 67, 74])], lines: [{ p: 45, label: "Support", kind: "up" }], marks: [{ i: 6, side: "up", label: "Hammer at support" }] } },
      { t: "Before any trade, answer four questions. Which way is the trend? Which level is near? Where am I wrong? How much can I lose?", d: { bars: [...path([30, 38, 46, 54, 62, 57, 51]), [51, 52, 41, 51.5], [51.5, 58, 51, 57]], lines: [{ p: 57, label: "Buy", kind: "info" }, { p: 75, label: "Target", kind: "up" }, { p: 39, label: "Stop-loss", kind: "down" }] } },
      { t: "Practice with pretend money first. If you can't win with pretend money, real money will not fix it.", d: { bars: upTrend } },
    ],
    quiz: [
      { q: "Which setup is stronger?", opts: ["A hammer in the middle of nowhere", "A hammer at support in an uptrend"], a: 1, why: "Three hints agree. It can still fail, so the stop-loss stays." },
      { q: "You don't know where your stop-loss goes. What now?", opts: ["Trade anyway", "Skip this trade"], a: 1, why: "If you don't know where you are wrong, you don't have a plan." },
    ],
  },
];

