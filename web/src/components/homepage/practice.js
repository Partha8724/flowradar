// Lazy, isolated simulation. No scanner data, exchange credentials or order APIs.
export function mountPractice(host,initial){
const root=host.shadowRoot || host.attachShadow({mode:"open"})
let closed=false
root.innerHTML="<style>*{box-sizing:border-box}:host{margin:auto;background:#080e10;color:#ecf5f4;font:15px/1.6 \"Inter Variable\",Inter,sans-serif;max-width:1580px;color-scheme:dark}#top{position:relative}canvas{width:100%;display:block}#hits button{position:absolute;opacity:0;padding:0}#hits button:is(:hover,:focus-visible){opacity:1;background:#ffffff0b;border-color:#8ff7c8}\nmain{padding:0 3.75% 40px}button,a,select,input,textarea{font:inherit;border-radius:10px;padding:10px 15px;border:1px solid #293639;color:#e5eeeb;background:#101a1c;max-width:100%}button,a,select{cursor:pointer;text-decoration:none;font-weight:bold;font-size:14px;transition:.2s}button:hover,a:hover{border-color:#78eec0}button.on,a{background:#73efbf;color:#08221c}button:disabled{opacity:.4}nav,.row{display:flex;align-items:center;gap:9px;flex-wrap:wrap}nav{margin:26px 0}nav button{flex:1 1 17%;white-space:nowrap}h1,h2,h3{letter-spacing:-.04em;line-height:1.12;margin:10px 0 18px}h2{font-size:clamp(28px,4vw,52px)}h3{font-size:23px}p,small,footer{color:#a7bcbb}p{max-width:78ch}small{display:block;font-size:13px}b{color:#70eac0}.down{color:#ff8795}.label{font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:#83d8bd;font-weight:bold}\nsection{padding:clamp(17px,3vw,44px);background:linear-gradient(125deg,#111e20,#0c1416);border:1px solid #253337;border-radius:20px;scroll-margin-top:12px}article{padding:18px;border:1px solid #2a3839;border-radius:14px;background:#0c1517;min-width:0}strong{display:block;font-size:22px;letter-spacing:-.035em;margin:4px 0}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(225px,100%),1fr));gap:13px;margin:24px 0}input[type=range]{accent-color:#64e4af;flex:1;min-width:100px;padding:0}textarea{width:100%}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;white-space:nowrap;font-size:14px;font-variant-numeric:tabular-nums}td,th{padding:13px 16px 13px 0;border-bottom:1px solid #243032;text-align:left}th{color:#99b1ae}footer{margin:30px auto 0;font-size:13px}.bottom{justify-content:space-between;margin-top:28px}.bottom a{display:inline-block}.meter{background:#fc7886;height:5px;border-radius:5px;overflow:hidden;margin:10px 0}.meter i{background:#73efbf;display:block;height:100%}#notice{color:#ffce80}.replay{border-top:1px solid #263233;padding:18px 0 0}.replay span{font-variant-numeric:tabular-nums}#top{margin:auto}#top,nav{scroll-margin-top:95px} :host{display:block}\n@media(max-width:760px){#top{max-width:510px}main{padding:10px 4% 90px}nav{gap:6px;margin:20px 0}nav button{flex:1 1 45%;font-size:13px;padding:11px 3px}.replay input{order:4;flex-basis:100%}:host{font-size:14px}.replay button{font-size:12px;padding:9px}section{border-radius:15px}}\n@media(prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}@keyframes reveal{from{opacity:.5;transform:translateY(8px)}}}\n</style><div id=\"practice\"><div id=\"top\"><canvas aria-label=\"Illustrative market chart\"></canvas><div id=\"hits\"></div></div>\n<main><div class=\"row replay\"><button id=\"play\">Replay</button><input id=\"time\" aria-label=\"Replay clock\" type=\"range\" min=\"120\" max=\"480\" value=\"480\"><span id=\"clock\"></span><button id=\"end\">End of session</button></div><div id=\"notice\" role=\"status\"></div><nav aria-label=\"Ten workspaces\"></nav><div id=\"content\"></div>\n<footer>Practice data only · All trades, markets and wallets in this exercise are fictional.</footer></main></div>"
const mint='#73efbf',white='#f6f8f7',muted='#a4b1b0',red='#fc7886',gold='#f9cb79',ink='#070c0d',line='#ffffff1c';
function kit(g){
function box(x,y,w,h,c,r=0,b){g.beginPath();g.roundRect(x,y,w,h,r);g.fillStyle=c;g.fill();if(b){g.lineWidth=1;g.strokeStyle=b;g.stroke()}}
function path(coords,c,width=1,fill=false){g.beginPath();coords.forEach(([x,y],i)=>i?g.lineTo(x,y):g.moveTo(x,y));if(fill){g.closePath();g.fillStyle=c;g.fill()}else{g.lineWidth=width;g.strokeStyle=c;g.stroke()}}
function grad(x,y,X,Y,colors){let a=g.createLinearGradient(x,y,X,Y);colors.forEach((c,i)=>a.addColorStop(i/(colors.length-1),c));return a}
function light(x,y,w,h,col){g.save();g.translate(x,y);g.scale(w,h);let a=g.createRadialGradient(0,0,0,0,0,1);a.addColorStop(0,col);a.addColorStop(1,col.slice(0,7)+'00');g.fillStyle=a;g.fillRect(-1,-1,2,2);g.restore()}
function text(s,x,y,n=14,c=white,b=400,align='left',ls=0){g.font=b+' '+n+'px "Inter Variable",Inter, sans-serif';g.textAlign=align;g.letterSpacing=ls+'px';g.fillStyle=c;g.fillText(s,x,y);return g.measureText(s).width}
function dot(x,y,r,c){g.beginPath();g.arc(x,y,r,0,7);g.fillStyle=c;g.fill()}
return {box,path,grad,light,text,dot}}
function logo(g,x,y,s){
const {box,grad,dot,light}=kit(g);g.save();g.translate(x,y);g.scale(s/64,s/64)
box(0,0,64,64,grad(0,0,0,64,['#1c1f26','#07080a']),15,'#ffffff22');light(43,19,36,34,'#1fc77e38')
g.strokeStyle='#ffffff21';g.lineWidth=2;g.beginPath();g.arc(32,32,22,0,7);g.stroke()
for(let [x,a,b,u,v,c] of [[20,34,48,37,8,'#ffffff80'],[32,23,47,27,15,'#ffffffe8'],[44,11,45,15,24,'#3ee09a']]){box(x-1.2,a,2.4,b-a,c,1);box(x-4,u,8,v,c,2)}g.restore()
}
const names=['Market intelligence','Whale radar','Chart studio','Signal record','Strategy lab','Meme monitor','Global markets','My workspace','Academy','Research desk']
const routes=['study','whales','charts/big','signals/record','strategies/test','memes','forex','alerts','learn','radar']
const assets=['BTC','ETH','SOL','EUR/USD','Gold','Silver'],prices=[95800,3450,182,1.09,2400,29]
let asset=0,period=1,layer=0,section=initial,cut=480
function sample(k){
 let seed=317+k*11029,random=()=>((seed=seed*16807%2147483647)/2147483647),p=prices[k]
 return Array.from({length:480},(_,i)=>{
 let o=p,r=random(),u=prices[k]*(k===3?.00035:.00125),v=(.22+random()**3)*[2e6,1e6,5e5,0,0,0][k],b=v*(.2+.53*r+.11*random())
 p+=u*(2*r-.96+.29*Math.sin(i/9+k))
 return {i,o,c:p,h:Math.max(p,o)+random()*u*.62,l:Math.min(p,o)-random()*u*.62,b,s:v-b}
 })
}
const series=assets.map((_,k)=>sample(k)),sum=a=>a.reduce((s,x)=>s+x,0),mean=a=>sum(a)/a.length
function bars(k=asset,n=period,end=cut){
 let a=series[k].slice(0,end),out=[]
 for(let i=0;i+n<=a.length;i+=n){let g=a.slice(i,i+n);out.push({i,o:g[0].o,c:g.at(-1).c,h:Math.max(...g.map(x=>x.h)),l:Math.min(...g.map(x=>x.l)),b:sum(g.map(x=>x.b)),s:sum(g.map(x=>x.s))})}
 return out
}
function stats(a){
 let last=a.at(-1),prev=a.slice(-21,-1),b=sum(a.map(x=>x.b)),s=sum(a.map(x=>x.s)),hi=Math.max(...prev.map(x=>x.h)),lo=Math.min(...prev.map(x=>x.l)),p=last.c
 return {b,s,hi,lo,p,delta:100*(p/a[0].o-1),state:p>hi?'Above range':p<lo?'Below range':'Inside range',avg:mean(a.slice(-20).map(x=>x.c))}
}
const fmt=(v,k=asset)=>v.toLocaleString('en-US',{minimumFractionDigits:k===3?5:2,maximumFractionDigits:k===3?5:2}),cash=x=>'$'+(x/1e6).toFixed(2)+'M',pct=v=>(v>0?'+':'')+v.toFixed(2)+'%',tm=i=>String(Math.floor(i/60)).padStart(2,'0')+':'+String(i%60).padStart(2,'0')
function desk(g,m,hover=-1){
 const {box,path,text,dot,grad,light}=kit(g),W=m?390:1440,H=m?883:806,P=m?15:54,links=[]
 const link=(x,y,w,h,label,action)=>links.push({x,y,w,h,label,action})
 const session=bars().slice(-96),a=session.slice(m?-48:-96),q=stats(session),up=stats(a).delta>=0,teal='#55e7b1',pink='#ff7588',grey='#98a9ab',border='#253334',panel='#0e1719'
 box(0,0,W,H,'#080e10');light(W*.73,110,575,265,'#0b665637')
 logo(g,P,19,32);text('FlowRadar',P+40,42,20,white,700,'left',-.8)
 if(!m){['Intelligence','Charts','Strategy lab','Academy','Research'].forEach((t,i)=>{let x=345+i*146;text(t,x,41,15,i?grey:white,i?400:700);link(x,15,130,44,t,'s'+[0,2,4,8,9][i])});box(345,66,84,2,teal)}
 box(W-P-124,20,124,30,'#302918',16);dot(W-P-108,35,3,gold);text('SIMULATION',W-P-97,39,11,gold,700,'left',1)
 box(0,68,W,1,border)
 text('Market intelligence',P,m?111:137,m?30:44,white,700,'left',m?-1.3:-2)
 text('Sample session   /   '+tm(cut)+' UTC   /   '+(m?'Replay':'No live orders'),P,m?136:169,m?12:15,grey)
 for(let i=0;i<3;i++){
 let x=m?P+i*122:W-P-534+i*181,y=m?155:98,w=m?115:172
 box(x,y,w,59,i===asset?'#133029':panel,12,i===asset?'#347b65':border)
 let z=stats(bars(i,1).slice(-60));text(assets[i],x+12,y+23,14,white,700);text(pct(z.delta),x+12,y+45,13,z.delta>=0?teal:pink,700)
 const xs=bars(i,1).slice(-40).map(x=>x.c),low=Math.min(...xs)
 path(xs.map((v,j)=>[x+68+j*(w-80)/39,y+43-(v-low)/(Math.max(...xs)-low)*28]),z.delta>=0?teal:pink,1.6)
 link(x,y,w,59,assets[i]+' · last hour','a'+i)
 }
 let Y=m?230:206,B=m?360:916,D=m?351:530
 box(P,Y,B,D,panel,18,border)
 let X=P+20
 text(assets[asset]+' / USDT',X,Y+32,15,white,700)
 text('$'+fmt(q.p),X,Y+70,m?25:34,white,700,'left',-1)
 text(pct(stats(a).delta),X+(m?169:238),Y+68,14,up?teal:pink,700)
 ;[1,3,5].forEach((v,i)=>{let x=P+B-148+i*43;box(x,Y+14,39,29,v===period?'#28413e':'#152023',8);text(v+'m',x+19,Y+33,13,v===period?white:grey,700,'center');link(x,Y+10,40,37,v+' minutes','p'+v)})
 let T=Y+103,L=X,R=P+B-(m?77:113),h=m?151:279
 let hi=Math.max(...a.map(x=>x.h)),lo=Math.min(...a.map(x=>x.l)),dx=(R-L)/a.length,py=v=>T+9+(hi-v)/(hi-lo)*(h-18)
 for(let i=0;i<5;i++){let y=py(lo+(hi-lo)*i/4);box(L,y,R-L,1,'#ffffff0e');if(Math.abs(y-py(q.p))>19)text(fmt(lo+(hi-lo)*i/4),P+B-12,y+4,m?10:12,grey,400,'right')}
 for(let v of [q.hi,q.lo])box(L+(a.length-21)*dx,py(v)-4,dx*21,8,v===q.hi?'#ff758839':'#55e7b138')
 let peak=Math.max(...a.map(x=>x.b+x.s)),hist=Array(22).fill(0)
 a.forEach((z,i)=>{
 let x=L+(i+.5)*dx,c=z.c>=z.o?teal:pink
 if(i%(m?16:16)===0){box(x,T,1,h+43,'#ffffff09');text(tm(z.i),x,T+h+(m?39:64),11,grey)}
 box(x-.6,py(z.h),1.2,py(z.l)-py(z.h),c);box(x-dx*.33,Math.min(py(z.c),py(z.o)),dx*.66,Math.max(1.2,Math.abs(py(z.o)-py(z.c))),c,1)
 let v=(m?21:40)*(z.b+z.s)/peak;box(x-dx*.34,T+h+(m?21:40)-v,dx*.68,v,c+'82')
 hist[Math.min(21,Math.floor((hi-z.c)/(hi-lo)*22))]+=z.b+z.s
 })
 if(layer===0)path(a.slice(9).map((z,i)=>[L+(i+9.5)*dx,py(mean(a.slice(i,i+10).map(x=>x.c)))]),gold,1.5)
 if(layer===1)hist.forEach((v,i)=>{let d=v/Math.max(...hist)*(m?65:155);box(R-d,T+9+i*(h-18)/22,d,(h-18)/22-1,'#9eb7ff85')})
 if(layer===2)a.forEach((z,i)=>{if(z.b+z.s>peak*.78)dot(L+(i+.5)*dx,py(z.c),5,z.b>z.s?teal:pink)})
 let y=py(q.p);g.setLineDash([3,4]);path([[L,y],[R,y]],grey);g.setLineDash([]);box(R,y-10,P+B-R-5,20,'#203e38',4);text(fmt(q.p),P+B-10,y+4,m?10:13,teal,700,'right')
 if(hover>=L&&hover<R){let z=a[Math.floor((hover-L)/dx)];box(hover,T,1,h,white);box(L,T-20,220,23,'#233336',5);text(tm(z.i)+'   Close   '+fmt(z.c),L+9,T-4,12)}
 ;['SMA 10','Volume profile','High volume'].forEach((t,i)=>{let x=X+[0,77,207][i];text(t,x,Y+D-20,12,i===layer?gold:grey,700);link(x-4,Y+D-42,[75,123,97][i],38,t,'l'+i)})
 let A=m?P:P+B+20,F=m?Y+D+12:Y,U=W-P-A
 box(A,F,U,m?270:D,panel,18,border)
 let x=A+22,w=U-44
 text('Session brief',x,F+(m?34:43),m?20:25,white,700,'left',-.7)
 text(q.state,A+U-20,F+(m?33:42),13,gold,700,'right')
 let b=q.b/(q.b+q.s)
 let f=F+(m?69:100)
 text('Aggressive buys',x,f,13,grey);text('Aggressive sells',x+w,f,13,grey,400,'right')
 text(cash(q.b),x,f+30,22,teal,700);text(cash(q.s),x+w,f+30,22,pink,700,'right')
 box(x,f+45,w*b-2,6,teal,3);box(x+w*b+2,f+45,w*(1-b)-2,6,pink,3)
 text((100*b).toFixed(1)+'% buy volume  ·  '+session.length+' bars',x,f+75,13,grey)
 ;[['Prior 20-bar high',q.hi,pink],['Prior 20-bar low',q.lo,teal],['20-bar average',q.avg,white]].forEach(([t,v,c],i)=>{let y=f+(m?111:135)+i*(m?32:52);box(x,y-(m?21:31),w,1,border);text(t,x,y,14,grey);text(fmt(v),x+w,y,15,c,700,'right')})
 if(!m){box(x,F+377,w,1,border);text('WHAT TO WATCH',x,F+418,11,teal,700,'left',1.6);[q.p>q.avg?'Price is above its 20-bar average.':'Price is below its 20-bar average.',b>.5?'Buyers took more liquidity.':'Sellers took more liquidity.','Trade direction alone cannot reveal','who opened or closed a position.'].forEach((t,i)=>text(t,x,F+445+i*21,14,i<2?white:grey))}
 if(!m)text('Illustrative data   /   Select a market or interval, then explore the tools below.',P,778,14,grey)
 return links
}

const container=root.querySelector('#practice')
const $=s=>root.querySelector(s),cv=$('canvas'),g=cv.getContext('2d'),mobile=()=>host.clientWidth<=760
let rule=0,cost=5,lang=0,limit=500000,watch=[0,1],alarms={},notes='',timer=null,layout=0,quiz=-1,token=0
try{
 const saved=JSON.parse(localStorage.getItem('fr.practice.v1'))
 if(saved){
  if(Array.isArray(saved.watch)) watch=[0,1,2].filter(i=>saved.watch.includes(i))
  for(let i=0;i<3;i++) if(Number.isFinite(saved.alarms?.[i])&&saved.alarms[i]>0)alarms[i]=saved.alarms[i]
  layout=saved.layout===1?1:0
  if(typeof saved.notes==="string")notes=saved.notes.slice(0,3000)
 }
}catch{}
function save(){try{localStorage.setItem('fr.practice.v1',JSON.stringify({watch,alarms,layout,notes}))}catch{$('#notice').textContent='Storage unavailable. Changes last until you close this tab.'}}
const btn=(t,v,on=false)=>`<button data-go="${v}" class="${on?'on':''}">${t}</button>`,row=s=>`<div class="row">${s}</div>`,cards=a=>`<div class="cards">${a.map(s=>`<article>${s}</article>`).join('')}</div>`,metric=(k,v,h='')=>`<small>${k}</small><strong>${v}</strong><small>${h}</small>`,tone=v=>`<b class="${v<0?'down':''}">${pct(v)}</b>`,tabs=(a,p,v)=>row(a.map((s,i)=>btn(s,p+i,i===v)).join('')),table=(h,a)=>`<div class="scroll"><table><thead><tr>${h.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${a.map(r=>`<tr>${r.map(x=>`<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
function paint(reset=true,hover=-1){
 let m=mobile(),w=m?390:1440,h=m?883:806
 if(cv.width!==2*w){cv.width=w*2;cv.height=h*2;g.setTransform(2,0,0,2,0,0)}
 const links=desk(g,m,hover)
 if(reset)$('#hits').innerHTML=links.map(l=>`<button aria-label="${l.label}" data-go="${l.action}" style="left:${l.x*100/w}%;top:${l.y*100/h}%;width:${l.w*100/w}%;height:${l.h*100/h}%"></button>`).join('')
}
const rules=['Trend crossover','Range break','Pullback']
function test(k=rule){
 let a=bars(),orders=[],position=null,equity=1,peak=1,dd=0
 for(let i=21;i<a.length;i++){
 let x=a[i-1],prior=a.slice(i-21,i-1),avg=mean(prior.map(z=>z.c)),enter=[x.c>avg&&prior.at(-1).c<=avg,x.c>Math.max(...prior.map(z=>z.h)),x.c<avg*.997][k]
 if(!position&&enter)position={start:i,open:a[i].o}
 if(position&&i-position.start>=6){
 let close=a[i].o,net=(close/position.open*(1-cost/10000)/(1+cost/10000)-1)*100
 equity*=1+net/100;peak=Math.max(peak,equity);dd=Math.max(dd,1-equity/peak)
 orders.push({...position,end:i,close,net});position=null
 }
 }
 return {orders,position,net:(equity-1)*100,dd:dd*100,wins:orders.filter(o=>o.net>0).length}
}
function corr(k){
 let ret=j=>bars(j,1).slice(-60).map(x=>x.c/x.o-1),a=ret(asset),b=ret(k),x=mean(a),y=mean(b)
 return sum(a.map((v,i)=>(v-x)*(b[i]-y)))/Math.sqrt(sum(a.map(v=>(v-x)**2))*sum(b.map(v=>(v-y)**2)))
}
function report(){
 let a=bars(),q=stats(a.slice(-96)),t=test()
 return ['FLOWRADAR   /   SIMULATED RESEARCH',assets[asset]+'   '+period+'m   '+tm(cut)+' UTC','Close '+fmt(q.p),'Previous 20-bar range '+fmt(q.lo)+' to '+fmt(q.hi),'Buy '+cash(q.b)+' / Sell '+cash(q.s),rules[rule]+'   '+cost+' bps per side',t.orders.length+' closed trades. Net '+pct(t.net)+'. Closed-equity drawdown '+pct(-t.dd), 'Synthetic bars. No real orders or predictive claims.','Analyst notes',notes].join('\n')
}
function content(){
 let a=bars(),q=stats(a.slice(-96)),t=test(),r=''
 const config=tabs(rules,'r',rule)+`<p>Simulated long trades enter at the next bar’s open and exit six bars later. One position at a time. ${['Enter when price moves above the previous 20-bar average from at or below that level.','Enter after a close above the previous 20 highs.','Enter after a close more than 0.3% below the prior 20-bar average.'][rule]} Costs apply on both sides. No other slippage or funding.</p>`+row('Fee per side '+[0,5,10,20].map(v=>btn(v+' bps','c'+v,cost===v)).join(''))
 if(section===0){
 let matches=[]
 for(let i=21;i+6<a.length;i++){let z=stats(a.slice(i-20,i+1));if(z.state===q.state&&(z.p>z.avg)===(q.p>q.avg))matches.push(a[i+6].c/z.p-1)}
 r=`<h3>${assets[asset]} is ${q.p>q.avg?'above':'at or below'} its 20-bar average.</h3><p>${(100*q.b/(q.b+q.s)).toFixed(1)}% of volume came from aggressive buyers across ${Math.min(96,a.length)} completed bars. This measures which side crossed the spread. It cannot identify institutions or distinguish new longs from shorts closing.</p>`+cards([metric('Prior ceiling',fmt(q.hi),'Highest high before the latest bar'),metric('Prior floor',fmt(q.lo),'Lowest low before the latest bar'),metric('Similar cases',matches.length,matches.filter(v=>v>0).length+' ended higher six bars later')])+`<p>Cases match the current range state and side of the average. They may overlap. This short simulation cannot estimate future odds. A close beyond either boundary changes the range reading.</p>`+row(btn('Inspect large trades','s1')+btn('Compare rules','s4'))
 }
 if(section===1){
 let events=bars(asset,1).flatMap(z=>[z.b,z.s].map((v,j)=>({v:v*.62,i:z.i,side:j?'Sell':'Buy',price:z.c}))).filter(x=>x.v>=limit).reverse()
 r=`<p>Illustrative executions drawn from the selected market’s simulated minute flow. Wallet activity is a separate sample. No identity is inferred.</p>`+row([100000,500000,1000000].map(v=>btn(cash(v)+' +','v'+v,v===limit)).join(''))+cards([metric('Matching trades',events.length),metric('Largest trade',events.length?cash(Math.max(...events.map(x=>x.v))):'—'),metric('Example transfer','Wallet 07 → 12','Illustration only · unrelated to executions')])+table(['Latest UTC','Side','Size','Price'],events.slice(0,10).map(e=>[tm(e.i),`<b class="${e.side==='Sell'?'down':''}">${e.side}</b>`,cash(e.v),fmt(e.price)]))+`<p><a href="#/whales/wallets">Explore wallet moves ↗</a></p>`
 }
 if(section===2)r=tabs(['Moving average','Volume profile','High volume'],'l',layer)+`<p>${['Gold tracks the average of the last ten visible closes.','Bars on the right group each visible candle’s entire volume by closing price. This approximates the distribution.','Dots highlight candles with more than 78% of peak visible volume. Colour indicates which side traded more.'][layer]} Red and green bands show the previous 20-bar high and low. Liquidations require a separate feed and are excluded from these candles.</p>`+row(btn('View selected overlay ↑','top')+'<a href="https://flowradar.dpdns.org/#/liquidations" target="_blank" rel="noopener">Liquidation map ↗</a>')
 if(section===3||section===4){
 r=config+cards([metric('Closed trades',t.orders.length,t.wins+' winners · '+(t.orders.length-t.wins)+' losses or flat'),metric('Win rate',t.orders.length?pct(100*t.wins/t.orders.length).replace('+',''):'—'),metric('Net return',tone(t.net),'Compounded · simulated'),metric('Drawdown',pct(-t.dd),'Closed positions only')])
 if(section===4)r+=`<p>Paper replay · ${t.position?'Position open at '+fmt(t.position.open):'No open position'}. Move the clock to advance every strategy automatically. Open positions are excluded from results.</p>`+row(btn(timer?'Pause replay':'Replay from start','play')+btn('Step one bar','step')+btn('See trades','s3'))+table(['Rule','Trades','After costs','Drawdown'],rules.map((s,i)=>{let x=test(i);return [s,x.orders.length,tone(x.net),tone(-x.dd)]}))
 else r+=table(['Entry UTC','Open','Exit UTC','Close','After costs'],t.orders.slice().reverse().map(o=>[tm(a[o.start].i),fmt(o.open),tm(a[o.end].i),fmt(o.close),tone(o.net)]))+row(btn('Export trades CSV','csv'))
 }
 if(section===5){
 let labels=['MINT','ORBIT','PICO'],mocks=labels.map((s,i)=>({s,move:stats(bars(i,1).slice(-60)).delta*25,share:[18,63,36][i],pool:[315000,18000,77000][i],i}))
 r=`<p>Fictional tokens ranked by one-hour change. Compare the size of the pool and how much the ten largest wallets hold before interpreting a jump.</p>`+cards(mocks.slice().sort((a,b)=>b.move-a.move).map(x=>metric(x.s,tone(x.move),'Pool $'+fmt(x.pool)+' · Top 10 hold '+x.share+'%')+`<div class="meter"><i style="width:${100-x.share}%"></i></div>`+btn('Inspect swaps','t'+x.i,x.i===token)))+`<h3>${labels[token]} · recent simulated swaps</h3>`+table(['Time','Wallet','Side','USD'],bars(token,1).slice(-5).reverse().map(x=>[tm(x.i),'W'+(x.i%11+1),x.b>x.s?'Buy':'Sell',fmt((x.b+x.s)/900)]))
 }
 if(section===6)r=`<p>Compare simulated 60-minute moves. Correlation uses the latest 60 one-minute returns against ${assets[asset]}. A single hour is a small sample.</p>`+cards(assets.map((s,k)=>{let z=stats(bars(k,1).slice(-60));return metric(s+' · '+fmt(z.p,k),tone(z.delta),'Correlation '+corr(k).toFixed(2))+`<div class="meter"><i style="width:${50+50*corr(k)}%"></i></div>`}))
 if(section===7)r=`<p>Watchlist, layout and notes stay in this browser when local storage is available. Thresholds only appear during this simulation. No messages are sent.</p>`+tabs(['Compact','Detailed'],'d',layout)+cards(assets.slice(0,3).map((s,i)=>metric(s,fmt(bars(i,1).at(-1).c,i),layout?'Last hour '+pct(stats(bars(i,1).slice(-60)).delta):'')+btn(watch.includes(i)?'★ Watching':'☆ Add','w'+i,watch.includes(i))))+watch.map(i=>`<p><label>${assets[i]} alert at or above <input data-price="${i}" type="number" min="0" step="any" value="${alarms[i]||''}" placeholder="Price"></label></p>`).join('')+btn('Save alert levels','save')
 if(section===8){
 let l=[['Why do buys and sells differ?','Every execution has two sides. The aggressive side is the one taking available liquidity. Does a market buy prove a new long was opened?','Yes','No','A buy can also close a short.'],['खरीद और बिक्री अलग क्यों दिखती हैं?','हर सौदे में खरीदार और विक्रेता होते हैं। क्या मार्केट बाय से साबित होता है कि नई लॉन्ग पोज़िशन खुली है?','हाँ','नहीं','खरीद से शॉर्ट पोज़िशन भी बंद हो सकती है।'],['ক্ৰয় আৰু বিক্ৰীৰ পৰিমাণ বেলেগ কিয় দেখা যায়?','প্ৰতিটো লেনদেনত ক্ৰেতা আৰু বিক্ৰেতা থাকে। বজাৰ দৰত কিনিলেই নতুন লং পজিচন খোলা বুলি নিশ্চিত হ’ব পাৰিনে?','হয়','নোৱাৰি','কিনি শ্বৰ্ট পজিচনো বন্ধ কৰিব পাৰি।']][lang]
 r=tabs(['English','हिन्दी','অসমীয়া'],'g',lang)+`<article lang="${['en','hi','as'][lang]}" style="margin-top:20px"><h3>${l[0]}</h3><p>${l[1]}</p>${tabs(l.slice(2,4),'q',quiz)}<p>${quiz<0?'':(quiz?'✓ ':'✗ ')+l[4]}</p></article>`
 }
 if(section===9)r=`<p>Prepare a handoff for another analyst. This draft stays local. Exports include the session snapshot and your notes. Shared editing and team permissions are outside this preview.</p><article style="white-space:pre-wrap">${report().split('Analyst notes')[0]}</article><p><label>Analyst notes<textarea id="notes" rows="4" maxlength="3000" placeholder="Evidence, uncertainties and next checks"></textarea></label></p>`+row(btn('Download brief','report')+btn('Export trades CSV','csv'))
 return r
}
function render(){
 paint()
 $('nav').innerHTML=names.map((s,i)=>btn(s,'s'+i,section===i)).join('')
 $('#clock').textContent=tm(cut)+' UTC'
 $('#time').value=cut
 $('#play').textContent=timer?'Pause':cut===480?'Replay':'Play'
 $('#notice').textContent=watch.filter(i=>alarms[i]>0&&bars(i,1).at(-1).c>=alarms[i]).map(i=>assets[i]+' reached '+alarms[i]).join(' · ')
 $('#content').innerHTML=`<section><div class="label">${String(section+1).padStart(2,"0")} / ${assets[asset]} · ${period}m · Simulation</div><h2>${names[section]}</h2>${content()}<div class="row bottom"><a href="#/${routes[section]}">Open ${['market study','whale trades','charts','signal record','strategy tester','meme tokens','forex','alerts','chart school','radar'][section]} ↗</a>${btn('Back to chart ↑','top')}</div></section>`
 if(section===9)$('#notes').value=notes
}
function stop(){clearInterval(timer);timer=null}
function toggle(restart=false){if(timer)stop();else{if(section===7||section===9)section=0;if(restart||cut===480)cut=120;timer=setInterval(()=>{cut=Math.min(480,cut+period);if(cut===480)stop();render()},900)}render()}
function download(name,s){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([s],{type:'text/plain;charset=utf-8'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)}
function act(v){
 if(v==='play')return toggle(true)
 if(v==='top')return $('#top').scrollIntoView()
 if(v==='step'){stop();cut=Math.min(480,cut+period);return render()}
 if(v==='report')return download('FlowRadar-Simulation.txt',report())
 if(v==='csv'){let a=bars();return download('FlowRadar-Trades.csv','simulation,asset,interval_minutes,rule,fee_bps_per_side,entry_utc,open,exit_utc,close,net_pct\n'+test().orders.map(o=>['yes',assets[asset],period,rules[rule],cost,tm(a[o.start].i),o.open,tm(a[o.end].i),o.close,o.net].join(',')).join('\n'))}
 if(v==='save'){root.querySelectorAll('[data-price]').forEach(e=>alarms[e.dataset.price]=Number(e.value)>0?Number(e.value):0);save();return render()}
 let n=Number(v.slice(1)),k=v[0]
 if(k==='a')asset=n
 if(k==='p')period=n
 if(k==='l')layer=n
 if(k==='r')rule=n
 if(k==='c')cost=n
 if(k==='v')limit=n
 if(k==='t')token=n
 if(k==='d'){layout=n;save()}
 if(k==='g'){lang=n;quiz=-1}
 if(k==='q')quiz=n
 if(k==='w'){watch=watch.includes(n)?watch.filter(i=>i!==n):[...watch,n];save()}
 if(k==='s'){section=n;if([7,9].includes(n))stop()}
 render()
 if(k==='s')$('nav').scrollIntoView()
}
container.addEventListener('click',e=>{if(e.target.dataset.go){const action=e.target.dataset.go;act(action); Array.from(root.querySelectorAll('button[data-go]')).find(b=>b.dataset.go===action)?.focus({preventScroll:true})}})
container.addEventListener('input',e=>{if(e.target.id==='notes'){notes=e.target.value;save()}})
if(initial>0)requestAnimationFrame(()=>{if(!closed)$('nav').scrollIntoView()})
$('#play').onclick=()=>toggle()
$('#end').onclick=()=>{stop();cut=480;render()}
$('#time').oninput=e=>{stop();cut=Number(e.target.value);render()}
cv.onpointermove=e=>{if(e.pointerType==='mouse')paint(false,e.offsetX*cv.width/2/cv.clientWidth)}
cv.onpointerleave=()=>paint(false)
const resize=()=>paint()
window.addEventListener("resize",resize)
document.fonts?.ready.then(()=>{if(!closed)paint()})
render()

return ()=>{
 closed=true
 stop()
 window.removeEventListener("resize",resize)
 root.replaceChildren()
}
}
