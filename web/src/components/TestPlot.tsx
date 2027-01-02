import { useEffect, useRef } from "react";
import { createChart, ColorType, type SeriesMarker, type UTCTimestamp } from "lightweight-charts";
import { axisType, candleInk, chartGrid } from "../chartStyle";
import type { Fill } from "../deskMath";
import { price } from "../format";

export default function TestPlot({bars,trades,split}:{bars:number[][];trades:Fill[];split:number}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(()=>{
    if (!box.current || !bars.length) return;
    const chart = createChart(box.current,{
      autoSize:true, grid:chartGrid, timeScale:{timeVisible:true},
      layout:{background:{type:ColorType.Solid,color:"transparent"},...axisType,attributionLogo:false}
    });
    const series = chart.addCandlestickSeries({...candleInk(),priceFormat:{type:"custom",formatter:price,minMove:0.00000001}});
    series.setData(bars.map(([t,open,high,low,close])=>({time:t as UTCTimestamp,open,high,low,close})));
    const marks:SeriesMarker<UTCTimestamp>[]=[];
    for(const t of trades) {
      marks.push({time:t.at as UTCTimestamp,position:"belowBar",shape:"arrowUp",color:"#6be4bc"});
      marks.push({time:t.end as UTCTimestamp,position:"aboveBar",shape:"arrowDown",color:"#ff8195"});
    }
    if (bars[split]) marks.push({time:bars[split][0] as UTCTimestamp,position:"aboveBar",shape:"circle",color:"#ffbf54",text:"Holdout"});
    series.setMarkers(marks.sort((a,b)=>a.time-b.time));
    chart.timeScale().fitContent();
    return ()=>chart.remove();
  },[bars,trades,split]);
  return <>
    <div ref={box} className="labPlot" role="img" aria-label="Closed candle test chart with simulated entries and exits"/>
    <small><span className="up">↑ Entry</span> · <span className="down">↓ Exit</span> · {trades.length} closed trades · Gold marks the start of the later 30%.</small>
  </>
}
