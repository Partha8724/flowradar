import {useSyncExternalStore} from "react";

const languages=["English","हिन्दी","বাংলা","অসমীয়া"] as const;
export type Language=typeof languages[number];
const key="fr.study.language";
function read():Language{
  try{
    const saved=localStorage.getItem(key);
    return languages.find(x=>x===saved)??"English";
  }catch{return "English";}
}
let current=read();
const listeners=new Set<()=>void>();
function subscribe(fn:()=>void){
  listeners.add(fn);
  return ()=>{listeners.delete(fn);};
}
export function language(next:Language){
  current=next;
  try{localStorage.setItem(key,next);}catch{/* Keep the preference for this tab. */}
  listeners.forEach(fn=>fn());
}
const translations:Record<string,string>={
  "Support": "সমৰ্থন",
  "Resistance": "প্ৰতিৰোধ",
  "Demand zone": "চাহিদাৰ অঞ্চল",
  "Supply zone": "যোগানৰ অঞ্চল",
  "Gap": "মূল্যৰ ব্যৱধান",
  "Order block (buy)": "ক্ৰয়ৰ অৰ্ডাৰ ব্লক",
  "Order block (sell)": "বিক্ৰীৰ অৰ্ডাৰ ব্লক",
  "Falling trend": "নিম্নমুখী ধাৰা",
  "Rising trend": "ঊৰ্ধ্বমুখী ধাৰা",
  "Liquidity high": "উচ্চ দামৰ লিকুইডিটি",
  "Liquidity low": "নিম্ন দামৰ লিকুইডিটি",
  "Trade value": "লেনদেনৰ মূল্য",
  "Large trades": "বৃহৎ লেনদেন",
  "Resting orders": "অপেক্ষাৰত অৰ্ডাৰ",
  "New exposure": "নতুন পজিচন",
  "Est. longs": "আনুমানিক লং",
  "Est. shorts": "আনুমানিক শ্বৰ্ট",
  "Waiting orders": "অপেক্ষাৰত অৰ্ডাৰ",
  "Waiting for fresh trades": "নতুন লেনদেনৰ বাবে অপেক্ষা কৰি থকা হৈছে",
  "Price outside level": "দাম এই সীমাৰ বাহিৰত",
  "Upward pressure": "দাম বঢ়াৰ চাপ",
  "Downward pressure": "দাম কমাৰ চাপ",
  "Wait for agreement": "সূচকবোৰৰ মিললৈ অপেক্ষা কৰক",
  "Most large-trade volume": "বৃহৎ লেনদেনৰ সৰ্বাধিক মূল্য",
  "Top estimated longs": "সৰ্বাধিক আনুমানিক লং",
  "Top estimated shorts": "সৰ্বাধিক আনুমানিক শ্বৰ্ট",
  "Pro or trial": "Pro বা বিনামূলীয়া পৰীক্ষা",
  "No reading": "তথ্য নাই",
  "Level map": "মূল্যস্তৰৰ মানচিত্ৰ",
  "Follow price": "দাম অনুসৰণ কৰক",
  "Above": "ওপৰৰ সীমা",
  "Below": "তলৰ সীমা",
  " → watch ": " → লক্ষ্য ৰাখক ",
  " · no higher level mapped": " · ইয়াতকৈ ওপৰৰ স্তৰ নাই",
  " · no lower level mapped": " · ইয়াতকৈ তলৰ স্তৰ নাই",
  "Rank by": "ক্ৰম নিৰ্ধাৰণৰ ভিত্তি",
  "levels · select to highlight": "টা স্তৰ · চাৰ্টত চাবলৈ বাছক",
  "Buy / sell": "ক্ৰয় / বিক্ৰী",
  "Large buy / sell": "বৃহৎ ক্ৰয় / বিক্ৰী",
  "Est. long / short": "আনুমানিক লং / শ্বৰ্ট",
  "Bid / ask now": "বৰ্তমানৰ ক্ৰয় / বিক্ৰীৰ অৰ্ডাৰ",
  "Show fewer": "কমকৈ দেখুৱাওক",
  "Show all ": "সকলো দেখুৱাওক · ",
  " levels": "টা স্তৰ",
  "Partial window · ": "আংশিক তথ্য · ",
  " min available. ": " মিনিটৰ তথ্য আছে। ",
  "How the checks work": "সূচকবোৰ কেনেকৈ কাম কৰে",
  "Inside": "সীমাৰ ভিতৰত",
  "Nearest": "আটাইতকৈ ওচৰৰ",
  "Pin": "স্থিৰ কৰক",
  "Buy trades": "ক্ৰয়ৰ লেনদেন",
  "Sell trades": "বিক্ৰীৰ লেনদেন",
  "Long pressure": "লং পজিচনৰ চাপ",
  "Short pressure": "শ্বৰ্ট পজিচনৰ চাপ",
  "Est. trades": "আনুমানিক লেনদেন",
  "Long & short pressure · Pro or trial": "লং আৰু শ্বৰ্টৰ চাপ · Pro বা বিনামূলীয়া পৰীক্ষা",
  "Awaiting futures position data": "ফিউচাৰ্ছ পজিচনৰ তথ্যলৈ অপেক্ষা কৰি থকা হৈছে",
  "Pinned · inside": "স্থিৰ · ভিতৰত",
  "Pinned · outside": "স্থিৰ · বাহিৰত",
  "Auto": "স্বয়ংক্ৰিয়",
  "% buys": "% ক্ৰয়",
  "Side split unavailable": "ক্ৰয় আৰু বিক্ৰীৰ পৃথক তথ্য নাই",
  "Zone counts unavailable · waiting for a fresh reading": "এই অঞ্চলৰ নতুন তথ্যলৈ অপেক্ষা কৰি থকা হৈছে",
  "Market study": "বজাৰ বিশ্লেষণ",
  "Check a breakout, test a rule or practise with simulated funds.": "ব্ৰেকআউট পৰীক্ষা কৰক, নিয়ম যাচাই কৰক বা কাল্পনিক ধনেৰে অনুশীলন কৰক।",
  "Market radar ↗": "বজাৰ ৰাডাৰ ↗",
  "Load coin": "কইন চাওক",
  "Futures": "ফিউচাৰ্ছ",
  "Spot": "স্পট",
  "Data saver": "ডেটা সঞ্চয়",
  "Checking access…": "প্ৰৱেশৰ অনুমতি পৰীক্ষা কৰি থকা হৈছে…",
  "Price alerts ↗": "দামৰ জাননী ↗",
  "Order book ↗": "অৰ্ডাৰ বুক ↗",
  "Practice account": "অনুশীলন একাউণ্ট",
  "Back to study": "বিশ্লেষণলৈ উভতি যাওক",
  "· closed ": "· বন্ধ হোৱাৰ সময় ",
  "· manual refresh": "· নিজে আপডেট কৰক",
  "· auto refresh": "· স্বয়ংক্ৰিয় আপডেট",
  "Refresh": "আপডেট কৰক",
  "Reading completed candles…": "সম্পূৰ্ণ কেণ্ডেলৰ তথ্য পঢ়ি থকা হৈছে…",
  "Unavailable": "তথ্য নাই",
  "How to read this": "কেনেকৈ বুজিব",
  "Candle changes · newest on the right · bars capped at ±1.53%": "কেণ্ডেলৰ পৰিৱৰ্তন · নতুনটো সোঁফালে · দণ্ডৰ সীমা ±১.৫৩%",
  "Rule builder": "নিয়ম তৈয়াৰ কৰক",
  "Direction": "দিশ",
  "Up": "ওপৰলৈ",
  "Down": "তললৈ",
  "Reset rule": "নিয়ম পুনৰ নিৰ্ধাৰণ কৰক",
  "Completed matches": "সম্পূৰ্ণ হোৱা মিল",
  "Positive after costs": "খৰচৰ পিছত লাভ",
  "Mean after costs": "খৰচৰ পিছত গড় ফলাফল",
  "Worst result": "আটাইতকৈ বেয়া ফলাফল",
  "Rupee simulation": "টকাৰে অনুশীলন",
  "Starting balance · ₹": "আৰম্ভণিৰ ধন · ₹",
  "Ending balance": "শেষৰ ধন",
  "Net change": "মুঠ পৰিৱৰ্তন",
  "Largest drawdown": "শীৰ্ষৰ পৰা সৰ্বাধিক পতন",
  "Review outcomes": "ফলাফল চাওক",
  "Enter a coin such as BTC.": "BTCৰ দৰে এটা কইনৰ নাম দিয়ক।",
  "Delayed feed. Showing history only.": "তথ্য পলমকৈ আহিছে। কেৱল পুৰণি তথ্য দেখুওৱা হৈছে।",
  "Continuous history unavailable. Check the coin and market, then refresh.": "ধাৰাবাহিক তথ্য নাই। কইন আৰু বজাৰ পৰীক্ষা কৰি পুনৰ আপডেট কৰক।",
  "We compare the last completed candle with the previous 20. A close beyond that range counts as a breakout. Support requires at least 1.5× average volume and 60% aggressive trading in that direction. These are descriptive thresholds. Price can reverse.": "শেষৰ সম্পূৰ্ণ কেণ্ডেলটোক আগৰ ২০টা কেণ্ডেলৰ সৈতে তুলনা কৰা হয়। দাম সেই সীমাৰ বাহিৰত বন্ধ হ’লে তাক ব্ৰেকআউট বোলা হয়। সমৰ্থনৰ বাবে লেনদেনৰ পৰিমাণ গড়ৰ অন্ততঃ ১.৫ গুণ আৰু সেই দিশৰ সক্ৰিয় লেনদেন অন্ততঃ ৬০% হ’ব লাগে। দাম পুনৰ বিপৰীত দিশে যাব পাৰে।",
  "Pro compares the same coin on spot and futures using a shared source and closing time. Data saver loads 120 candles on demand and skips the comparison.": "Pro-ত একে উৎস আৰু একে সময়ত বন্ধ হোৱা কেণ্ডেল ব্যৱহাৰ কৰি একেটা কইনৰ স্পট আৰু ফিউচাৰ্ছৰ তুলনা কৰা হয়। ডেটা সঞ্চয় চালু থাকিলে অনুৰোধ অনুসৰি ১২০টা কেণ্ডেল দেখুওৱা হয় আৰু তুলনা কৰা নহয়।",
  "Spot and futures combined where available. Long and short values are estimates. Large trades do not identify institutions. Scenarios are conditional.": "উপলব্ধ হ’লে স্পট আৰু ফিউচাৰ্ছৰ তথ্য একেলগে দেখুওৱা হয়। লং আৰু শ্বৰ্টৰ মূল্য আনুমানিক। বৃহৎ লেনদেনৰ পৰা কোনো প্ৰতিষ্ঠান চিনাক্ত কৰিব নোৱাৰি। সম্ভাৱ্য দিশ নিৰ্দিষ্ট চৰ্তৰ ওপৰত নিৰ্ভৰশীল।",
  "A direction needs at least 20 trades in this zone and a 1.5× imbalance in the same direction for trade value, visible bids versus asks, and new exposure estimated from open interest. Opposing large trades can cancel it. These filters have no validated prediction accuracy. Orders may be cancelled. The next level is the nearest separate band in this view. Trendlines use their last closed value. Liquidity marks unswept swing highs and lows. Overlapping levels can include the same trades. A dash means unavailable. Large-trade history can be partial after startup.": "এই অঞ্চলত অন্ততঃ ২০টা লেনদেন হ’ব লাগিব। লেনদেনৰ মূল্য, দৃশ্যমান ক্ৰয় আৰু বিক্ৰীৰ অৰ্ডাৰ আৰু অ’পেন ইণ্টাৰেষ্টৰ পৰা অনুমান কৰা নতুন পজিচন—তিনিওটাতে একেটা দিশৰ পৰিমাণ আনটো দিশৰ অন্ততঃ ১.৫ গুণ হ’ব লাগিব। বিপৰীত দিশৰ বৃহৎ লেনদেনে এই ইংগিত বাতিল কৰিব পাৰে। পূৰ্বানুমানৰ শুদ্ধতা প্ৰমাণিত হোৱা নাই। অৰ্ডাৰ বাতিল হ’ব পাৰে। পৰৱৰ্তী স্তৰ হৈছে আটাইতকৈ ওচৰৰ পৃথক মূল্যসীমা। ট্ৰেণ্ডলাইনে শেষৰ সম্পূৰ্ণ কেণ্ডেলৰ মান ব্যৱহাৰ কৰে। লিকুইডিটিয়ে এতিয়াও পাৰ নোহোৱা স্থানীয় শীৰ্ষ আৰু নিম্ন দাম দেখুৱায়। দুটা অঞ্চল মিলিলে একেটা লেনদেন দুয়োটাতে থাকিব পাৰে। ডেছ মানে তথ্য নাই। আৰম্ভণিতে বৃহৎ লেনদেনৰ তথ্য আংশিক হ’ব পাৰে।",
  "Buy and sell counts combine aggressive trades across available spot and futures feeds. The bar shows the share of buys by count. A second spanning multiple prices is split by price range. One trader can make many trades. Long and short pressure count futures buys and sells during intervals of rising open interest (OI). These estimates cannot identify individual positions. Counts refresh every second while visible. OI updates separately. A dash means missing data.": "স্পট আৰু ফিউচাৰ্ছত ক্ৰেতা বা বিক্ৰেতাই আৰম্ভ কৰা লেনদেন ইয়াত গণনা কৰা হয়। দণ্ডটোৱে সংখ্যাৰ হিচাপত ক্ৰয়ৰ অংশ দেখুৱায়। এক ছেকেণ্ডতে একাধিক দামত লেনদেন হ’লে মূল্যসীমা অনুসৰি ভাগ কৰা হয়। এজন ব্যক্তিয়ে বহু লেনদেন কৰিব পাৰে। অ’পেন ইণ্টাৰেষ্ট (OI) বঢ়াৰ সময়ৰ ফিউচাৰ্ছ ক্ৰয় আৰু বিক্ৰীৰ পৰা লং আৰু শ্বৰ্টৰ চাপ অনুমান কৰা হয়। ইয়াৰ পৰা ব্যক্তিগত পজিচন চিনাক্ত কৰিব নোৱাৰি। পৃষ্ঠাটো খোলা থাকিলে প্ৰতি ছেকেণ্ডত সংখ্যা আপডেট হয়। OI পৃথকভাৱে আপডেট হয়। ডেছ মানে তথ্য নাই।",
  "Minimum volume ×": "ন্যূনতম পৰিমাণ ×",
  "Side share % · 0 skips": "দিশৰ অংশ % · ০ দিলে বাদ",
  "Consecutive candles": "একেলগে কিমানটা কেণ্ডেল",
  "From hour · IST": "আৰম্ভণিৰ সময় · IST",
  "Until hour · IST": "শেষ সময় · IST",
  "Hold for bars": "কিমানটা কেণ্ডেল ধৰি ৰাখিব",
  "Total costs %": "মুঠ খৰচ %",
  "Stop monitoring": "নিৰীক্ষণ বন্ধ কৰক",
  "Monitor in this tab": "এই টেবত নিৰীক্ষণ কৰক",
  "Require a 20-bar breakout": "২০টা কেণ্ডেলৰ সীমা অতিক্ৰম কৰাটো প্ৰয়োজনীয়",
  "Watching the latest close while this page stays open.": "এই পৃষ্ঠাটো খোলা থকালৈকে শেষৰ বন্ধ দাম নিৰীক্ষণ কৰা হ’ব।",
  "· same close": "· একে সময়ৰ বন্ধ দাম",
  "% buy trades": "% ক্ৰয়ৰ লেনদেন",
  "Live level analysis": "মূল্যস্তৰৰ পোনপটীয়া বিশ্লেষণ",
  "Follow a price zone": "মূল্যৰ এটা অঞ্চল অনুসৰণ কৰক",
  "Rank levels by": "মূল্যস্তৰ সজোৱাৰ ভিত্তি",
  "Zone trade counts": "অঞ্চলৰ লেনদেনৰ সংখ্যা",
  "Trade direction is unavailable on the latest candle. Set side share to 0 for a price and volume test.": "শেহতীয়া কেণ্ডেলৰ লেনদেনৰ দিশ উপলব্ধ নহয়। দাম আৰু পৰিমাণ পৰীক্ষা কৰিবলৈ দিশৰ অংশ ০ কৰক।",
  "Hypothetical results enter at the next open and exit at the chosen close. Overlapping trades and gaps are skipped. Costs are an assumption. Funding and liquidation are excluded. Small samples and repeated tuning can mislead.": "এই কাল্পনিক পৰীক্ষাত পৰৱৰ্তী কেণ্ডেলৰ আৰম্ভণিৰ দামত প্ৰৱেশ আৰু বাছি লোৱা কেণ্ডেলৰ শেষ দামত প্ৰস্থান ধৰা হয়। একে সময়ৰ একাধিক লেনদেন আৰু অসম্পূৰ্ণ তথ্য বাদ দিয়া হয়। খৰচ আনুমানিক। ফাণ্ডিং আৰু লিকুইডেচন বাদ দিয়া হৈছে। কম নমুনা আৰু বাৰে বাৰে নিয়ম সলালে ফলাফল বিভ্ৰান্তিকৰ হ’ব পাৰে।",
  "Each trade uses the full remaining balance. Drawdown measures the largest decline from a previous peak at trade closes. Assumes constant exchange rates. No real money is used.": "প্ৰতিটো লেনদেনত বাকী থকা সকলো ধন ব্যৱহাৰ কৰা হয়। প্ৰতিটো লেনদেন শেষ হোৱাৰ পিছৰ ধনৰ হিচাপত আগৰ শীৰ্ষৰ পৰা সৰ্বাধিক পতন জোখা হয়। বিনিময় হাৰ স্থিৰ বুলি ধৰা হৈছে। প্ৰকৃত ধন ব্যৱহাৰ কৰা নহয়।",
  "No completed matches. ": "সম্পূৰ্ণ হোৱা মিল নাই। ",
  "Enter ₹1 to ₹10 crore. ": "১ টকাৰ পৰা ১০ কোটি টকাৰ ভিতৰত এটা পৰিমাণ দিয়ক। ",
  " simulated trades. ": "টা কাল্পনিক লেনদেন। "
};
export function translate(lang:Language,text:string){
  return lang==="অসমীয়া"&&Object.prototype.hasOwnProperty.call(translations,text)?translations[text]:text;
}
export function useLanguage(){
  const lang=useSyncExternalStore(subscribe,()=>current,()=>"English" as Language);
  return {lang,language,tr:(text:string)=>translate(lang,text)};
}
