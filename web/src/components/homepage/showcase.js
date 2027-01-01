// All market illustrations are static examples independent of the live scanner.
const mint='#73efbf',white='#f6f8f7',muted='#a4b1b0',red='#fc7886',gold='#f9cb79',ink='#070c0d',line='#ffffff1c';
function kit(g){
function box(x,y,w,h,c,r=0,b){g.beginPath();g.roundRect(x,y,w,h,r);g.fillStyle=c;g.fill();if(b){g.lineWidth=1;g.strokeStyle=b;g.stroke()}}
function path(coords,c,width=1,fill=false){g.beginPath();coords.forEach(([x,y],i)=>i?g.lineTo(x,y):g.moveTo(x,y));if(fill){g.closePath();g.fillStyle=c;g.fill()}else{g.lineWidth=width;g.strokeStyle=c;g.stroke()}}
function grad(x,y,X,Y,colors){let a=g.createLinearGradient(x,y,X,Y);colors.forEach((c,i)=>a.addColorStop(i/(colors.length-1),c));return a}
function light(x,y,w,h,col){g.save();g.translate(x,y);g.scale(w,h);let a=g.createRadialGradient(0,0,0,0,0,1);a.addColorStop(0,col);a.addColorStop(1,col.slice(0,7)+'00');g.fillStyle=a;g.fillRect(-1,-1,2,2);g.restore()}
function text(s,x,y,n=14,c=white,b=400,align='left',ls=0){g.font=b+' '+n+'px "Inter Variable", Inter, sans-serif';g.textAlign=align;g.letterSpacing=ls+'px';g.fillStyle=c;g.fillText(s,x,y);return g.measureText(s).width}
function dot(x,y,r,c){g.beginPath();g.arc(x,y,r,0,7);g.fillStyle=c;g.fill()}
return {box,path,grad,light,text,dot}}
function glass(g,t=0,scroll=0,tilt=0){
const {box,path,grad,light,text,dot}=kit(g);
g.save();g.translate(375,290);g.rotate(-scroll*.09);g.scale(1+scroll*.08,1+scroll*.08);g.translate(-375,-290);
light(445,305,364,265,'#087b634f');light(570,152,188,178,'#60edb814')
let seed=321;function random(){seed=seed*16807%2147483647;return seed/2147483647}
for(let i=0;i<470;i++){let x=90+random()*610,y=62+random()*450;g.globalAlpha=random()*.5;dot(x,y,.25+random()*.65,'#9efcdd')}g.globalAlpha=1;
const project=(x,z,y=0)=>{
 let a=.46+Math.sin(t*.32)*.048+tilt*.13+scroll*.41,dx=x*Math.cos(a)-z*Math.sin(a),dz=x*Math.sin(a)+z*Math.cos(a);
 let k=1200/(1200+dz),pitch=.29+scroll*.18;
 return [386+dx*k,420-(dz*pitch+y)*k]
}
for(let i=0;i<4;i++){
 let pts=[];for(let j=0;j<=200;j++){let a=j/100*Math.PI,r=176+i*55;pts.push(project(Math.cos(a)*r,Math.sin(a)*r))}
 g.setLineDash(i%2?[2,6]:[]);path(pts,i==1?'#82d8b94a':'#8ff7d526',.9);g.setLineDash([])
 let a=t*.18+i*2.3,r=176+i*55,[x,y]=project(Math.cos(a)*r,Math.sin(a)*r);light(x,y,14,9,'#57ffbb80');dot(x,y,2,'#beffe8')
}
for(let i=0;i<29;i++){
 let pts=[];for(let j=0;j<110;j++){let u=j/109,x=u*830-42,y=366+65*Math.sin(u*6.6+t*.22+i*.026)-110*u+Math.cos(u*15+i*.036)*30+i*3.1;pts.push([x,y])}
 path(pts,grad(0,0,750,0,['#61ffbf00','#65f7c323','#72ffb91e','#b1ffe936','#76ffe500']),.65)
}
let bars=[[51,110],[78,156],[109,182],[142,109],[127,204],[171,249],[197,152],[182,272],[237,335],[282,239],[270,356]]
function pillar(x,z,lo,hi,w,dir,stem){
 const green=dir>0,lum=green?'#96ffdb':'#ffc58a',c=green?'#1ac392':'#ea8644',dark=green?'#042921':'#411a0d'
 const corners=[[-1,-1],[1,-1],[1,1],[-1,1]]
 const plane=y=>corners.map(([a,b])=>project(x+a*w,z+b*w,y))
 let base=plane(lo),top=plane(hi),[X,Y]=project(x,z,hi),[B,D]=project(x,z,lo)
 let face=(i,j,f)=>{let p=[top[i],top[j],base[j],base[i]];path(p,f,1,true);path([...p,p[0]],green?'#aaffdf87':'#ffcb8987',stem?.45:.8)}
 face(0,1,grad(X-w,Y,X+w,D,stem?[lum,c,lum]:[lum,c,green?'#087460':'#94411f',dark,c]))
 face(0,3,grad(X,Y,X,D,[c,dark]));face(1,2,grad(X,Y,X,D,[green?'#39bd91':'#ff9e51',dark,green?'#0a725e':'#8c4321']))
 path(top,grad(X-w,Y-2,X+w,Y,[lum,c,lum]),1,true);path([...top,top[0]],lum,1)
 if(!stem){
 path([top[1],base[1]],lum,1.4);path([top[0],base[0]],lum,.8)
 for(let j=1;j<8;j++){let f=j/8;path([project(x+(2*f-1)*w,z-w,hi),project(x+(2*f-1)*w,z-w,lo)],'#fff1',.55)}
 light(X,Y,46,26,green?'#60ffc755':'#ffaf4b55');dot(...top[1],1.4,'#fff')
 }
}
for(let i=10;i>=0;i--){
 let x=(i-5)*55,z=23*Math.sin(i*.7),[a,b]=bars[i],s=10*Math.sin(t*.72+i*.91),lo=Math.min(a,b)+s,hi=Math.max(a,b)+s+Math.sin(t*.9+i)*8;
 let [X,Y]=project(x,z);light(X,Y,68,13,b>a?'#24edaa3e':'#ff945732')
 let [u,v]=project(x,z,lo);path([[X,Y],[u,v]],b>a?'#86ffd332':'#ffad7444',.7)
 pillar(x,z,lo-23-i%3*6,hi+22+i%4*6,1.7,b-a,true);pillar(x,z,lo,hi,15.5,b-a,false)
}
g.restore()
}
function candlePlot(g,x,y,w,h,count=64,mode=0){
 const {path,box,text,grad,dot}=kit(g);let seed=96;function random(){seed=seed*16807%2147483647;return seed/2147483647}
 const pts=[.23,.29,.19,.33,.57,.42,.51,.45,.36,.55,.68,.59,.75,.85,.68,.62,.74]
 let step=w/count,last=.22
 for(let i=0;i<6;i++)box(x,y+i*h/5,w,1,'#b5d5cf17')
 for(let i=0;i<9;i++)box(x+i*w/8,y,1,h,'#b5d5cf0b')
 if(mode===1){box(x,y+h*.22,w,h*.1,'#ff788622');box(x,y+h*.59,w,h*.1,'#40e8ab23')}
 for(let i=0;i<count;i++){
 let u=i/(count-1)*16,j=Math.floor(u),a=x+i*step,m=i===count-1?.74:pts[j]+(pts[j+1]-pts[j])*(u-j)+(random()-.5)*.135
 let A=y+h*(.87-.83*last),B=y+h*(.87-.83*m),col=m>last?'#34dca2':'#f96e80'
 let d=random()*.072*h;box(a+step*.44,Math.min(A,B)-d,1.1,Math.abs(A-B)+d+random()*.06*h,col)
 box(a+step*.12,Math.min(A,B),step*.7,Math.max(1.5,Math.abs(A-B)),col,.55)
 const volume=h*(.018+.075*random()+Math.abs(m-last)*.26);box(a+step*.12,y+h-volume,step*.7,volume,col+'66')
 last=m
 }
 g.setLineDash([3,4]);path([[x,y+.256*h],[x+w,y+.256*h]],'#62ffcb66');g.setLineDash([])
 if(mode===2){for(let [u,v,r] of [[.21,.42,10],[.46,.49,15],[.79,.19,11]]){dot(x+u*w,y+v*h,r*1.6,mint+'30');dot(x+u*w,y+v*h,r*.6,mint)}}
}
function topView(g,m,t=0,progress=0,tilt=0,part=0,artOnly=false,nativeApp=false){
const {path,box,text,dot,grad,light}=kit(g),W=m?390:1440,H=m?1186:1248,P=m?19:20,links=[];
function link(x,y,w,h,title,url){links.push([x,y,w,h,title,url])}
function arrow(x,y,color,angle=0){g.save();g.translate(x,y);g.rotate(angle);path([[-7,0],[6,0]],color,1.7);path([[0,-6],[6,0],[0,6]],color,1.7);g.restore()}
if(artOnly!==true){
box(0,0,W,H,ink);light(m?242:1110,m?505:321,m?303:550,m?300:433,'#0e61442c');
text("FLOWRADAR   /   OVERVIEW",P,m?36:48,m?10:13,muted,700,"left",1.2)
if(!m){for(const [label,url,x] of [["Trading tools","#tools",407],["Chart school","learn",565],["Plans","pricing",720]]){
 let a=text(label,x,48,15,muted,400);link(x-9,22,a+20,43,label,url)}}
const toolsShortcut=m&&!nativeApp
let X=m?(nativeApp?245:268):W-P-156,ww=m?(nativeApp?126:103):156;box(X,m?14:21,ww,m?35:43,'#ffffff09',25,'#ffffff39')
text(toolsShortcut?'All tools':'Open scanner',X+(m?15:18),m?36:48,m?12:14,white,700);arrow(X+ww-20,m?31:42,white,m?Math.PI/2:-.79)
link(X,m?14:21,ww,m?35:43,toolsShortcut?'All tools':'Open scanner',toolsShortcut?'#tools':'#desk')
box(P,m?63:84,W-2*P,1,line)
let start=m?98:178
box(P,start-5,25,2,mint);text('ORDER FLOW  /  ANALYTICS',P+36,start,m?10:12,mint,700,'left',1.6)
text('Follow the',P-3,m?158:287,m?52:94,white,700,'left',m?-3.2:-6)
text('money.',P-3,m?210:380,m?52:94,grad(P,0,P+(m?190:370),0,['#aeffe2','#4ce7ac']),700,'left',m?-3.2:-6)
const desc=m?['See where big trades land, how prices react','and which strategies hold up in replay.']:['See where big trades land, how prices react','and which strategies hold up in replay.']
desc.forEach((s,i)=>text(s,P,(m?244:435)+i*(m?22:30),m?15:20,'#b4c2c0',400,'left',-.36))
const y=m?290:514,ww1=m?159:201,hh=m?47:56
box(P,y,ww1,hh,mint,33);text('Explore tools',P+(m?18:26),y+hh/2+5,m?14:17,'#04251a',700);arrow(P+ww1-26,y+hh/2,'#04251a',Math.PI/2);link(P,y,ww1,hh,'Explore tools','#tools')
let xx=P+ww1+(m?21:34);text('View charts',xx,y+hh/2+5,m?14:17,white,700);arrow(xx+(m?97:119),y+hh/2,white,-.79);link(xx-5,y,m?120:148,hh,'View charts','charts')
}
if(artOnly!=="base"){g.save();g.translate(m?-6:662,m?333:82);if(m)g.scale(.534,.534);glass(g,t,progress,tilt);g.restore()}
if(artOnly===true)return
let yy=m?652:698
box(P,yy,W-2*P,1,line);text('01   /   MARKET DESK',P,yy+(m?32:50),m?10:12,mint,700,'left',1.6)
text('SAMPLE DATA',W-P,yy+(m?32:50),m?9:11,muted,700,'right',1.3)
text(['Read the tape.','Map the levels.','Follow large trades.'][part],P-1,yy+(m?75:120),m?30:52,white,700,'left',m?-1.3:-2.7)
let bx=m?P:W-P-391,by=yy+(m?94:83),bw=m?352:391
box(bx,by,bw,43,'#101718',24,line)
;['Order flow','Live zones','Whales'].forEach((s,i)=>{const dx=bx+i*bw/3;if(i===part)box(dx+4,by+4,bw/3-8,35,'#293635',22,'#ffffff14');text(s,dx+bw/6,by+27,m?13:14,i===part?white:muted,i===part?700:400,'center');link(dx,by,bw/3,43,s,'@'+i)})
const panelY=yy+(m?155:163),panelW=W-2*P
box(P,panelY,panelW,m?356:361,grad(0,panelY,0,panelY+360,['#141e20','#0c1315']),m?17:23,'#314043')
let px=P+(m?15:28),Y=panelY,chartW=m?320:panelW-433
dot(px+12,Y+34,12,'#ffad3d');text('₿',px+12,Y+40,16,'white',700,'center')
text('BTC / USDT',px+33,Y+39,m?14:17,white,700,'left',-.45)
text('15 min',px+chartW,Y+39,13,muted,400,'right')
text('$96,420.35',px,Y+(m?76:87),m?24:35,white,700,'left',-1.1)
text('+2.14%   24h',px+(m?143:210),Y+(m?74:84),m?12:14,mint,700)
candlePlot(g,px,Y+(m?97:113),chartW,m?138:197,m?45:96,part)
for(let i=0;i<4;i++)text(['00:00','06:00','12:00','18:00'][i],px+i*chartW/4,Y+(m?254:333),11,muted)
if(m){
 const info=[['Buy volume','$18.60M','Sell volume','$11.40M'],['Demand','$95,780','Supply','$96,860'],['Large buys','16 trades','Large sells','9 trades']][part]
 for(let i=0;i<2;i++){text(info[i*2],px+i*165,Y+286,12,muted);text(info[2*i+1],px+i*165,Y+310,18,i?red:mint,700)}
 box(px,Y+324,chartW,4,red,2);box(px,Y+324,chartW*.62,4,mint,2)
}else{
 const a=px+chartW+54;box(a-27,Y+22,1,315,line)
 text(['NET FLOW  /  5 MIN','ZONES  /  BTC','WHALE TRADES  /  BTC'][part],a,Y+44,12,muted,700,'left',1.2)
 let data=[[['BTC','+$7.20M',62],['ETH','−$1.60M',42],['SOL','+$946K',72],['XRP','+$271K',55]],[['Supply','$96,860',31],['Resistance','$96,650',46],['Support','$96,080',68],['Demand','$95,780',77]],[['Market buy','$482,600',88],['Market sell','$376,200',14],['Market buy','$228,540',67],['Market sell','$106,930',36]]][part]
 data.forEach(([s,v,b],i)=>{let y=Y+89+i*68;text(s,a,y,16,white,700);text(v,W-P-28,y,16,b>50?mint:red,700,'right');box(a,y+15,322,5,red,3);box(a,y+15,322*b/100,5,mint,3)})
}
return links
}
const collection=[
["Markets",[
["scanner","Scanner","Compare buying and selling","Rank the coins in your scanner by trade flow. Switch between spot and futures to see where activity differs.","flow","BTC  /  5 min","Buy  $18.6M","Sell  $11.4M","Net  +$7.2M"],
["today","Today","See the day in one map","Compare the day’s net buying and selling across coins and find the largest moves.","map","Net order flow","BTC","ETH","SOL"],
["radar","Market radar","Replay the move","Find a momentum shift, step through the candles and record what you noticed in your journal.","replay","BTC  /  Replay","09:30","09:45","10:00"],
["memes","Meme Tokens","Follow a token through each swap","Explore tracked Pump.fun and PumpSwap pools. Check liquidity and open the wallet behind a recent swap.","tape","SOL  /  Recent swaps","Buy    $1,840","Sell    $520","Buy    $760"],
["forex","Forex & gold","See metals beside currencies","Review gold, silver and currency pairs. See the available broker data and MT5 tools in one place.","lines","Watchlist","XAU / USD","XAG / USD","EUR / USD"],
["alerts","Alerts","Set a level and step away","Choose a price, large trade or flow condition. Link Telegram for notifications away from the dashboard.","alert","BTC  /  Price alert","Above $97,000","Order flow","Telegram"]
]],
["Charts",[
["charts/big","Charts","Give one market the full screen","Inspect candles and volume across timeframes without switching away from the symbol.","candles","BTC / USDT","15 min","Spot","Volume"],
["charts/multi","Multi-chart","Compare four charts together","Keep up to four instruments side by side to see which one moved first.","multi","Four markets","BTC","ETH","SOL"],
["zones","Live Zones","See what traded at each level","Compare buying and selling around support, resistance and order blocks.","zones","BTC  /  15 min","Resistance","Spot","Support"],
["coin/spot/BTCUSDT","Coin detail","Look inside the order book","Compare resting liquidity on the heatmap with executed trades and cumulative volume delta.","depth","BTC  /  Book depth","Bid","Mid","Ask"],
["liquidations","Liquidation map","Separate estimates from events","Explore possible liquidation levels and compare them with reported exchange liquidations.","heat","Estimated levels","Longs","Spot","Shorts"]
]],
["Whales",[
["whales","Whale trades","Spot a large execution","Read the side, time and size of market trades that stand out against a coin’s usual activity.","tape","Executed orders","BTC buy    $480K","ETH sell    $290K","SOL buy    $94K"],
["whales/orders","Big orders","Watch liquidity come and go","Track orders as they appear, fill or get pulled from the book.","steps","Order history","Placed","Part filled","Pulled"],
["whales/positions","Longs & shorts","Read shifts in positioning","Compare changes in futures open interest with trade flow to interpret possible position changes.","lines","Futures activity","Open interest","Volume","Net flow"],
["whales/wallets","Wallet moves","Follow transfers on-chain","Inspect reported transfers between addresses. A transfer alone does not identify a buy or sell.","steps","Transfer path","Wallet A","32 BTC","Wallet B"],
["whales/bigtraders","Big traders","Compare trader positioning","Look at how large trader accounts are positioned alongside the market’s money flow.","flow","Position split","Long  62%","Short  38%","Tracked accounts"],
["whales/traders","Top traders","Keep a trader in view","Open a trader’s public history and follow position changes for accounts you choose.","tape","Account activity","Opened   BTC","Closed   SOL","Added   ETH"]
]],
["Signals & tests",[
["signals","Signals","Read the setup first","Check the reasoning, entry, stop and targets. The page also explains when setups are paused.","levels","Illustrative setup","Entry    96,420","Stop    95,920","Target    97,420"],
["signals/record","Signal record","Check past outcomes","Review recorded signals, including stopped trades and results after costs.","tape","Past setups","BTC   Target hit","ETH   Stopped","SOL   Closed"],
["strategies","Strategies","Compare rules across coins","Review historical performance, trade counts and drawdowns for the available strategies.","lines","Historical tests","Trend","Breakout","Reversal"],
["strategies/test","Strategy tester","Test your own entry and exit","Choose conditions and replay the rules on past prices. Historical tests do not predict future results.","steps","Rule sequence","Entry","Exit","Backtest"],
["study","Market study","Investigate a price move","Examine a move, build a set of conditions and check the outcome on chart history.","replay","Study  /  Candle history","Setup","Trigger","Review"],
["truth","Truth Check","Check the math in a trading tip","Paste a tip to examine the numbers behind its claims, including the distance to a stop.","levels","Risk comparison","Entry    100","Risk    2","Reward    4"]
]],
["Bots & trading",[
["signals/bots","Strategy bots","Replay a bot’s decisions","Inspect historical entries, stops and exits. Review exclusions before opting into simulated trades.","replay","Paper strategy","Entry","Trail","Exit"],
["bot/master","Master Trader","Inspect the master bot","Review its activity and the rules it follows as market conditions change.","steps","Demo bot","Observe","Evaluate","Record"],
["bot/arena","Bot Arena","Compare bots after costs","Check simulated trades, losses and net results side by side before choosing what to follow.","lines","Paper performance","Bot A","Bot B","Bot C"],
["bot/mine","My bot","Manage your demo bot","Open your bot’s existing settings to review its status, activity and demo account.","tape","Paper account","Mode    Demo","Risk    Limited","Status    Idle"],
["account","Trade","Review an order before sending","Access the existing trading account page. Check your account, market and order size before confirmation.","levels","Demo order","BTC / USDT","Market","100 USDT"]
]],
["Learn & access",[
["learn","Chart school","Learn one chart at a time","Work through the lesson path, from reading a candle to interpreting market structure.","candles","Lesson  /  Candles","Open","High","Close"],
["learn/practice","Practice","Try a chart exercise","Practise identifying chart patterns and check your answer without risking funds.","replay","Pattern practice","Read","Choose","Check"],
["learn/BTC/1h","Chart lessons","Find patterns in context","Inspect a BTC chart with markings for candle patterns and key price levels.","zones","BTC  /  1 hour","Pattern","Price","Support"],
["learn/words","Glossary","Decode the trading terms","Look up unfamiliar terms while you learn to read the market.","levels","Chart glossary","O    Open","H    High","L    Low"],
["pricing","Plans","Choose the access you need","Compare Free, Lite and Pro features and check the current trial terms on the pricing page.","steps","Membership","Free","Lite","Pro"],
["app","Android app","Take the desk with you","Open the Android download page for the available version, installation steps and updates.","phone","FlowRadar  /  Android","BTC","ETH","SOL"],
["help","Support","Get help from FlowRadar","Find the current support channels for questions about access, payments or the trading tools.","steps","Help desk","Question","Contact","Reply"]
]]]
function demo(g,row){
const {box,text,path,dot,grad,light}=kit(g),[,,,,kind,heading,...items]=row
box(0,0,360,195,grad(0,0,360,195,['#182524','#0d1416']),16)
text(heading,18,27,12,white,700);text('SAMPLE',341,27,9,muted,700,'right',1.3)
const colors=[mint,red,gold];
if(['zones','candles','replay'].includes(kind)){
 candlePlot(g,18,46,324,kind==='replay'?97:126,37,kind==='zones'?1:0)
 if(kind==='replay'){box(238,45,105,99,'#0d1515d8');box(236,45,1,100,mint);dot(236,145,4,mint);items.forEach((v,i)=>text(v,19+i*110,174,11,muted))}
}else if(kind==='map'){
 let list=[[18,46,132,128,'BTC','#12684f'],[154,46,112,75,'ETH','#793f49'],[270,46,72,75,'SOL','#23705c'],[154,125,76,49,'XRP','#204d44'],[234,125,53,49,'BNB','#733948'],[291,125,51,49,'DOGE','#175c49']]
 list.forEach(([x,y,w,h,s,c])=>{box(x,y,w,h,c,5);text(s,x+w/2,y+h/2+5,w>90?16:11,white,700,'center')})
}else if(kind==='multi'){
 ;['BTC','ETH','SOL','XRP'].forEach((s,i)=>{let x=18+i%2*164,y=46+Math.floor(i/2)*68;box(x,y,159,64,ink,5);text(s,x+6,y+13,9,white);let a=Array.from({length:23},(_,k)=>[x+6+k*6.6,y+33+12*Math.cos(k*.4+i)-Math.sin(k*1.2)*5]);path(a,i%2?red:mint,1.7)})
}else if(kind==='phone'){
 box(112,43,136,179,'#050908',17,'#708380');box(159,49,42,5,'#23322d',4)
 text('BTC / USDT',124,74,11,white,700);candlePlot(g,122,86,116,76,18);box(123,170,113,5,red,3);box(123,170,73,5,mint,3)
}else if(kind==='lines'){
 items.forEach((v,i)=>{let y=63+44*i;text(v,18,y+4,12,white);const a=Array.from({length:37},(_,k)=>[148+k*5.3,y+5*Math.cos(k*.43+i)-Math.sin(k*1.27)*3+(i===1?1:-1)*(k-18)*.42]);path(a,colors[i],1.7);dot(...a[36],3,colors[i])})
}else if(kind==='flow'){
 text(items[0],18,85,17,mint,700);text(items[1],342,85,17,red,700,'right');box(18,100,324,10,red,5);box(18,100,201,10,mint,5)
 text(items[2],18,149,16,white,700)
}else if(kind==='steps'){
 items.forEach((v,i)=>{let x=64+i*114;if(i<2){path([[x+25,98],[x+89,98]],'#5c756c');path([[x+82,94],[x+89,98],[x+82,102]],mint)}
 dot(x,98,23,'#203c34');text('0'+(i+1),x,103,14,mint,700,'center');text(v,x,148,12,white,700,'center')})
}else if(kind==='heat'||kind==='depth'){
 for(let i=0;i<16;i++){let c=i<8?red:mint,y=45+i*7
 if(kind==='depth'){box(18,y,45+Math.abs(8-i)*20+32*Math.sin(i*4),5,c+'72',2);text((96700-i*40).toLocaleString('en-US'),341,y+6,8,c,400,'right')}
 else for(let j=0;j<15;j++){g.globalAlpha=.09+.74*Math.pow((1+Math.sin(i*4+j*.16))*.5,4);box(18+j*21.6,y,21,6,c,1);g.globalAlpha=1}
 }
 if(kind==='heat')path(Array.from({length:33},(_,i)=>[18+i*10,115+9*Math.cos(i*.6)-i*1.35]),white,2)
 items.forEach((v,i)=>text(v,19+i*125,180,11,muted))
}else if(kind==='alert'){
 candlePlot(g,17,59,325,90,39);g.setLineDash([4,5]);path([[17,55],[342,55]],gold);g.setLineDash([]);box(195,43,147,24,'#312b1e',5);text(items[0],268,60,12,gold,700,'center');text('Notify via Telegram',18,176,12,white)
}else{
 items.forEach((s,i)=>{let y=44+i*46;box(15,y,330,39,'#ffffff08',7);dot(32,y+20,3.8,kind==='levels'?[gold,red,mint][i]:colors[i]);let [a,b]=s.split(/\s{2,}/);text(a,46,y+25,13,white,700);if(b)text(b,330,y+25,13,colors[i],700,'right');else box(252,y+17,77-i*14,5,colors[i]+'99',3)})
}
}

export function mountShowcase(host, nativeApp=false){
 const root=host.shadowRoot || host.attachShadow({mode:"open"})
 const lifetime=new AbortController(),signal=lifetime.signal
 let observer
 root.innerHTML=`<style>#fr{--accent:#73efbf;--dim:#a4b1b0;background:#070c0d;color:#f6f8f7;font:16px/1.5 "Inter Variable",Inter,sans-serif;overflow:clip}
#fr *{box-sizing:border-box}#fr :is(button,a){cursor:pointer;font:inherit;color:inherit;text-decoration:none;touch-action:manipulation}
#fr :focus-visible{outline:3px solid #ffc963;outline-offset:2px}
#fr .wrap{width:calc(100% - 2 * var(--desk-edge,24px));margin:auto}
#fr #home{position:relative;margin:auto;width:100%}
#fr canvas{display:block;width:100%;height:auto}
#fr .target{padding:0;border:none;position:absolute;display:block;background:transparent;border-radius:28px}
#fr .target:hover{background:#ffffff0d}
#fr .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
#fr .small{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;font-size:14px}
#fr #motion,#fr #launch{border:0;background:none;padding:8px 0;color:var(--accent);font-weight:700}
#fr #motion{color:var(--dim);font-weight:400}
#fr .sky{background:#eef4f0;color:#0b1615;margin:clamp(50px,7vw,130px) auto 0;padding-block:clamp(55px,7vw,120px)}
#fr h2,#fr h3,#fr p{margin:0}
#fr h2{font-size:clamp(37px,5vw,76px);letter-spacing:-.06em;line-height:1.05;max-width:18ch}
#fr .eyebrow{font-size:11px;letter-spacing:.16em;font-weight:700;color:var(--accent);text-transform:uppercase;margin-bottom:19px}
#fr .sky .eyebrow{color:#167351}
#fr .walk{display:grid;grid-template-columns:4fr 5fr;align-items:start;gap:7%}
#fr .scene{position:sticky;top:22vh;align-self:start;margin-top:12vh;border-radius:22px;background:#10191a;box-shadow:0 40px 60px -34px #0e352c77;overflow:hidden;transform:perspective(1150px) rotateY(var(--tilt,0deg));transition:transform .32s}
#fr .step{min-height:58vh;display:flex;flex-direction:column;justify-content:center;align-items:flex-start;padding-block:48px}
#fr h3{font-size:clamp(25px,2.7vw,43px);letter-spacing:-.047em;line-height:1.12}
#fr .step p{margin:18px 0;color:#40534d;max-width:39ch;font-size:clamp(16px,1.48vw,21px)}
#fr .step a{border-bottom:1px solid #508875;font-weight:700;font-size:15px;padding:5px 0}
#fr #tools{padding-block:88px 65px;scroll-margin-top:95px}
#fr .tabs{display:flex;flex-wrap:wrap;gap:8px;margin:38px 0 24px}
#fr .tabs button{font-size:14px;padding:11px 17px;border:1px solid #334442;border-radius:25px;background:#0e1515}
#fr .tabs button[aria-pressed=true]{background:var(--accent);color:#062119;font-weight:700}
#fr .grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}
#fr .tool{display:flex;flex-direction:column;align-items:flex-start;border-radius:23px;padding:12px 12px 23px;border:1px solid #21312f;background:#0e1617;transition:border-color .3s,transform .3s}
#fr .tool:hover{border-color:#527e71;transform:translateY(-3px)}
#fr .tool .eyebrow{margin:24px 12px 10px;font-size:10px}
#fr .tool h3{font-size:clamp(22px,1.8vw,29px);margin:0 12px;letter-spacing:-.038em;text-wrap:balance}
#fr .tool p{color:#b4c2c1;font-size:15px;margin:13px 12px 26px;line-height:1.6}
#fr .tool a{display:flex;align-items:center;justify-content:space-between;width:calc(100% - 24px);margin:auto 12px 0;font-size:14px;font-weight:700;color:var(--accent);border-top:1px solid #253331;padding-top:14px}
#fr .tool a:after,#fr .step a:after{content:' ↗';font-size:17px}
#fr .caption{font-size:13px;color:var(--dim);margin-top:16px;max-width:76ch}
#fr footer{border-top:1px solid #263433;padding:40px 0 58px;display:flex;gap:20px;flex-wrap:wrap;font-size:13px;color:#b4c2c1}
#fr footer a:hover,#fr #launch:hover{text-decoration:underline}
#fr footer b{margin-right:auto;color:white}
@media(min-width:2100px){#fr .grid{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:1060px){#fr .grid{grid-template-columns:repeat(2,minmax(0,1fr))}#fr .walk{gap:4%}}
@media(max-width:760px){#fr #home{max-width:520px}#fr .wrap{width:90%;max-width:510px}#fr .walk{display:flex;flex-direction:column-reverse;gap:0}#fr .scene{position:sticky;top:8px;z-index:1;width:100%;margin-top:32px;box-shadow:0 15px 32px -13px #0f322e77}
#fr .step{min-height:60vh;padding:48px 0}#fr .grid{grid-template-columns:1fr}#fr .tabs button{padding:9px 13px;font-size:13px}
#fr .small{font-size:12px}#fr #tools{padding-block:55px}#fr footer b{width:100%}}
@media(prefers-reduced-motion:reduce){#fr *{transition:none!important;animation:none!important;transform:none!important}}
</style><div id="fr">
<section id="home" aria-label="Market tools showcase"><h1 class="sr">FlowRadar. Follow the money.</h1><p class="sr">See where big trades land, how prices react and which strategies hold up in replay.</p>
<canvas id="cover" aria-label="Illustrated three-dimensional candles and a BTC market desk with sample data"></canvas><div id="controls"></div></section>
<div class="wrap small"><a id="launch" href="#/scanner">Open scanner ↗</a><button id="motion">Pause animation</button></div>
<section class="sky"><div class="wrap"><div class="eyebrow">02 &nbsp; / &nbsp; From observation to practice</div><h2>What happens after a big trade?</h2>
<div class="walk"><div id="steps"></div><div class="scene"><canvas id="scene" width="1080" height="585" aria-label="Sample charts that change with each chapter"></canvas></div></div>
</div></section>
<section class="wrap" id="tools"><div class="eyebrow">03 &nbsp; / &nbsp; Explore FlowRadar</div><h2>Find your next tool.</h2><p class="caption">These illustrations use sample data. Open a tool for current data. Some tools require sign-in or a subscription.</p>
<div class="tabs" role="group" aria-label="Tool categories"></div><div class="grid"></div></section>
</div>`
const Q=s=>root.querySelector('#fr '+s),base='#/';
const all=collection.flatMap(pair=>pair[1]),by=p=>all.find(row=>row[0]===p);
const cover=Q('#cover'),ctx=cover.getContext('2d'),back=document.createElement('canvas'),bg=back.getContext('2d'),mq=matchMedia('(max-width:760px)'),reduce=matchMedia('(prefers-reduced-motion: reduce)')
let m=false,w,h,scale=1,t=0,tilt=0,target=0,progress=0,part=0,paused=reduce.matches,last=0,inView=true,raf=0,lastStage=-1;
function draw(){
 ctx.setTransform(1,0,0,1,0,0);ctx.drawImage(back,0,0);
 ctx.save();ctx.scale(scale,scale);ctx.beginPath();ctx.rect(0,m?339:85,w,m?312:612);ctx.clip();
 topView(ctx,m,t,progress,tilt,part,true);ctx.restore()
}
function run(time){
 raf=0
 if(paused||!inView||document.hidden)return;
 if(time-last>=33){
 t+=Math.min(time-last,55)*.001;last=time;tilt+=(target-tilt)*.09
 progress+=(Math.min(1,Math.max(0,-cover.getBoundingClientRect().top/(cover.clientWidth*.56)))-progress)*.12
 draw()
 }
 wake()
}
function wake(){if(!signal.aborted&&!paused&&!raf&&inView&&!document.hidden)raf=requestAnimationFrame(run)}
function label(){Q('#motion').textContent=paused?'Play animation':'Pause animation'}
Q('#motion').onclick=()=>{paused=!paused;label();wake()}
function changeView(idx){
 part=idx;topView(bg,m,0,0,0,part,'base',nativeApp);draw()
 Q('#launch').href=base+['scanner','zones','whales'][part]
 Q('#launch').textContent=['Open scanner ↗','Open Live Zones ↗','Open whale trades ↗'][part]
 Q('#controls').querySelectorAll('button').forEach((el,i)=>el.setAttribute('aria-pressed',String(i===part)))
 cover.setAttribute('aria-label',['Sample BTC order flow. 18.6 million dollars bought and 11.4 million sold.','Sample BTC demand at 95,780 and supply at 96,860.','Sample large trades. 16 buys and 9 sells.'][part])
}
function build(){
 m=mq.matches;w=m?390:1440;h=m?1186:1248;scale=m?2.5:1.5
 back.width=cover.width=Math.round(w*scale);back.height=cover.height=Math.round(h*scale);bg.scale(scale,scale)
 const links=topView(bg,m,0,0,0,part,'base',nativeApp),root=Q('#controls');root.replaceChildren()
 for(let [x,y,wide,high,title,url] of links){
 const btn=url.startsWith('@'),el=document.createElement(btn?'button':'a')
 el.className='target';el.style.cssText='left:'+100*x/w+'%;top:'+100*y/h+'%;width:'+100*wide/w+'%;height:'+100*high/h+'%'
 el.setAttribute('aria-label',title)
 if(btn)el.onclick=()=>changeView(Number(url.slice(1)))
 else if(url.startsWith('#')){el.href=url;el.onclick=e=>{e.preventDefault();(url==='#desk'?document.querySelector('.scannerPage'):Q(url))?.scrollIntoView({behavior:paused?'instant':'smooth'});if(url==='#tools')Q('.tabs button').focus({preventScroll:true})}}
 else{el.href=base+url;}
 root.append(el)
 }
 changeView(part);label();wake()
}
function art(el,row){let g=el.getContext('2d');g.setTransform(el.width/360,0,0,el.height/195,0,0);demo(g,row);el.setAttribute('aria-label',row[1]+' sample. '+row.slice(5).join(', '))}
function openPage(a,url){a.href=base+url;}
root.querySelectorAll('#fr [data-page]').forEach(a=>openPage(a,a.dataset.page))
function selectGroup(index){
 let grid=Q('.grid');grid.replaceChildren()
 Q('.tabs').querySelectorAll('button').forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)))
 collection[index][1].forEach((row,i)=>{
 let card=document.createElement('article');card.className='tool'
 card.innerHTML='<canvas width="900" height="488"></canvas><div class="eyebrow"></div><h3></h3><p></p><a></a>'
 let [canvas,name,title,desc,cta]=card.children
 name.textContent=row[1];title.textContent=row[2];desc.textContent=row[3];cta.textContent='Open '+row[1];openPage(cta,row[0]);art(canvas,row);grid.append(card)
 if(!paused&&card.animate)card.animate([{opacity:0,translate:'0 13px'},{opacity:1,translate:'0 0'}],{duration:400,delay:i*42,fill:'backwards',easing:'ease-out'})
 })
}
collection.forEach(([title],i)=>{let btn=document.createElement('button');btn.textContent=title;btn.onclick=()=>selectGroup(i);Q('.tabs').append(btn)})
const story=[
 ['whales','Find the trade.','A $480,000 buy appears on the tape. Start with the trade size, side and time. A large order alone cannot tell you what price will do next.'],
 ['zones','Look at the level.','Did buyers keep showing up at the same price? Compare buying and selling around the nearest zone.'],
 ['radar','Replay the reaction.','Move through the next candles one at a time. Record what you expected and how the market actually moved.'],
 ['signals/bots','Try it on paper.','Review exits, losses and past results, then decide whether to practise with a simulated balance.']
]
story.forEach(([p,title,body],i)=>{
 const el=document.createElement('article');el.className='step'
 el.innerHTML='<div class="eyebrow"></div><h3></h3><p></p><a></a>'
 const [n,h,d,a]=el.children;n.textContent='0'+(i+1)+'  /  '+by(p)[1];h.textContent=title;d.textContent=body
 a.textContent='Open '+by(p)[1];openPage(a,p);Q('#steps').append(el)
})
function stage(){
 const steps=Array.from(Q('#steps').children),center=innerHeight*(m?.69:.5)
 let distance=Infinity,index=0,ratio=0
 steps.forEach((el,i)=>{let r=el.getBoundingClientRect(),d=r.top+r.height/2-center;if(Math.abs(d)<distance){distance=Math.abs(d);index=i;ratio=d/r.height}})
 Q('.scene').style.setProperty('--tilt',paused?'0deg':Math.min(6,Math.max(-6,ratio*9))+'deg')
 if(index!==lastStage){lastStage=index;art(Q('#scene'),by(story[index][0]));if(!paused&&Q('#scene').animate)Q('#scene').animate([{opacity:.3,transform:'translateY(8px)'},{opacity:1,transform:'none'}],{duration:400,easing:'ease-out'})}
}
function init(){
 if(signal.aborted)return;
 build();selectGroup(0);stage();
 cover.parentElement.addEventListener('pointermove',e=>{if(e.pointerType==='mouse')target=e.clientX/innerWidth-.5})
 addEventListener('scroll',stage,{passive:true,signal});addEventListener('resize',()=>{if(m!==mq.matches)build();stage()},{signal})
 document.addEventListener('visibilitychange',wake,{signal})
 reduce.addEventListener('change',()=>{paused=reduce.matches;label();wake();stage()},{signal})
 if('IntersectionObserver' in window){observer=new IntersectionObserver(entries=>{inView=entries[0].isIntersecting;wake()});observer.observe(cover)}
}
init()
document.fonts?.ready.then(()=>{if(!signal.aborted){changeView(part);stage()}})
return () => {
 lifetime.abort()
 observer?.disconnect()
 cancelAnimationFrame(raf)
 root.replaceChildren()
}
}
