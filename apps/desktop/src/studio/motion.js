export function decorate(){
const q=s=>document.querySelector(s),all=s=>[...document.querySelectorAll(s)],brand=q('#brand')
all('.mark').forEach(m=>m.replaceWith(brand.content.cloneNode(true)))
let paused=matchMedia('(prefers-reduced-motion: reduce)').matches, clock=0, prevTime=0, dx=0,dy=0,tx=0,ty=0,burst=0;
const ribbon=document.createElement('canvas'),ctx=ribbon.getContext('2d')
ribbon.className='ribbon';ribbon.setAttribute('aria-hidden','true')
all('section>header').forEach(h=>{
 let b=document.createElement('button');b.className='motion plain';b.onclick=()=>{paused=!paused;syncMotion()};h.insertBefore(b,h.querySelector('.finder'))
})
function syncMotion(){
 document.body.classList.toggle('paused',paused)
 all('.motion').forEach(b=>{b.innerHTML=paused?'▶':'Ⅱ';b.title=paused?'Aktifkan animasi':'Jeda animasi';b.setAttribute('aria-label',b.title)})
}
syncMotion()
all('.msg,main>.grid>.box,article .line').forEach(b=>b.style.setProperty('--delay',Math.min(6,[...b.parentNode.children].indexOf(b))*.068+'s'))
document.addEventListener('pointermove',e=>{
 tx=e.clientX/innerWidth-.5;ty=e.clientY/innerHeight-.5
 let b=e.target.closest('.item.box');if(!b||paused)return
 let r=b.getBoundingClientRect(),x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;
 for(let [k,v] of Object.entries({rx:(.5-y)*7+'deg',ry:(x-.5)*7+'deg',px:x*100+'%',py:y*100+'%'}))b.style.setProperty('--'+k,v)
})
document.addEventListener('pointerdown',e=>{burst=1;tx=e.clientX/innerWidth-.5;ty=e.clientY/innerHeight-.5})
function drawRibbon(t){
 const host=q(':target .hero,:target .chat>header')
 if(!host)return
 if(ribbon.parentNode!==host)host.prepend(ribbon)
 let w=host.clientWidth,h=host.clientHeight,d=Math.min(devicePixelRatio,1.5)
 if(!w||!h)return
 if(ribbon.width!==Math.round(w*d)||ribbon.height!==Math.round(h*d)){ribbon.width=Math.round(w*d);ribbon.height=Math.round(h*d)}
 ctx.setTransform(d,0,0,d,0,0)
 ctx.clearRect(0,0,w,h)
 const {sin,cos,PI}=Math, cx=w*(.65+.032*sin(t*.46)+dx*.085),cy=h*(.5+.055*cos(t*.52)+dy*.18),R=Math.min(w*.19,h*.67)
 ctx.globalCompositeOperation='lighter'
 const halo=ctx.createRadialGradient(cx,cy,0,cx,cy,R*1.8)
 halo.addColorStop(0,'#8754ff54');halo.addColorStop(.62,'#6a30ee20');halo.addColorStop(1,'#4562ff00')
 ctx.fillStyle=halo;ctx.fillRect(0,0,w,h)
 for(let j=0;j<82;j++){
 let x=((j*.6180339+t*(.003+.001*(j%6)))%1)*w,y=(.5+.49*sin(j*71+t*.26))*h
 ctx.fillStyle='rgba(193,218,255,'+(.35+.3*sin(j+t*1.3))+')';ctx.fillRect(x,y,1+j%2,1+j%2)
 }
 const grad=ctx.createLinearGradient(w*.25,0,w,0)
 ;['#5831ff','#9762ff','#fa65e8','#9671ff','#578cff','#48ffed','#8386ff'].forEach((c,i)=>grad.addColorStop(i/6,c))
 ctx.strokeStyle=grad
 for(let j=0;j<36;j++){
 let f=j/35;ctx.globalAlpha=.12+.14*f;ctx.lineWidth=.85;ctx.beginPath()
 for(let i=0;i<=115;i++){
 let x=i/115, y=.53+.28*sin(10*x+t*.63+f*2)+.18*cos(x*17-t*.79+f*3)+dy*.14
 ctx.lineTo(x*w,y*h)
 }ctx.stroke()
 }
 ctx.globalAlpha=1
 let angle=t*.43+dx*.8,ca=cos(angle),sa=sin(angle),tilt=.86+sin(.5*t)*.31+dy*.55,ct=cos(tilt),st=sin(tilt)
 function point(u,v){
 let k=3*u+t*.53,r=.78+.25*cos(k)+.17*cos(v),x=r*cos(2*u),y=r*sin(2*u),z=.42*sin(k)+.17*sin(v)
 let X=x*ca-y*sa,Y=x*sa+y*ca,Z=Y*st+z*ct,s=R*(1+.12*Z+.12*burst)
 return [cx+X*s*1.38,cy+(Y*ct-z*st)*s,Z]
 }
 let count=22,N=158
 for(let j=0;j<count;j++){
 let v=2*PI*j/count
 ctx.beginPath()
 for(let i=0;i<=N;i++){
 let u=i*2*PI/N,P=point(u,v+4*u+t*.85)
 ctx.lineTo(P[0],P[1])
 }
 ctx.globalAlpha=.34+.21*cos(v+t);ctx.lineWidth=.75+.38*sin(v+t);ctx.stroke()
 }
 for(let i=0;i<66;i++){
 let u=i*.375+t*(.22+.04*(i%4)),P=point(u,8*i+t),size=1.2+.74*P[2]
 ctx.globalAlpha=.58+.36*sin(i+t*2);ctx.fillStyle=i%3?'#96eaff':'#ffcafa';ctx.beginPath();ctx.arc(P[0],P[1],size,0,2*PI);ctx.fill()
 }
 ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over'
}
function tick(now){
 if(!paused&&now-prevTime>=30){
 let dt=Math.min(.07,(now-prevTime)/1000);prevTime=now;clock+=dt;dx+=(tx-dx)*.09;dy+=(ty-dy)*.09;burst*=.90;drawRibbon(clock)
 }
 requestAnimationFrame(tick)
}
window.addEventListener('hashchange',()=>{drawRibbon(clock);let main=q(':target main');if(main)main.scrollTop=0})
window.addEventListener('resize',()=>drawRibbon(clock))
drawRibbon(0);requestAnimationFrame(tick)
const sigils=['M12 2 22 19H2Z M8 15 12 8 16 15Z','M4 3V21M19 3 6 16M11 11 20 21','M12 2 22 12 12 22 2 12ZM12 7 17 12 12 17 7 12Z','M3 17 7 6 12 19 17 5 21 16','M12 2Q12 12 22 12Q12 12 12 22Q12 12 2 12Q12 12 12 2Z','M4 3H15L20 8V21H4ZM8 12H16M8 16H14']
for(let s of ['#p0 .groups','#p26 main'])all(s+' .item .avatar').forEach((el,i)=>{
 el.innerHTML='<svg viewBox="0 0 24 24" stroke="white" fill="none" stroke-width="1.55" stroke-linejoin="round" stroke-linecap="round"><path d="'+sigils[i]+'"/></svg>'
 el.style.background='linear-gradient(142deg,'+['#9768ff,#442cd3','#ffac69,#e54568','#43e4cf,#0c6994','#578ffb,#3f37ad','#fa86de,#9734b3','#f8c876,#bc652a'][i]+')'
})
function fold(){
 if(innerWidth<=1000)document.body.classList.toggle('drawer')
 else document.body.classList.toggle('compact')
 syncFold()
}
function syncFold(){all('.fold').forEach(b=>b.setAttribute('aria-expanded',innerWidth<=1000?document.body.classList.contains('drawer'):!document.body.classList.contains('compact')))}
syncFold()
addEventListener('resize',syncFold)
addEventListener('hashchange',syncFold)
function motionSwitch(){paused=!paused;syncMotion()}
function theme(i){document.body.dataset.theme=i;q('#p9 select').selectedIndex=i}
function face(i){let e=document.createElementNS('http://www.w3.org/2000/svg','svg');e.setAttribute('viewBox','0 0 30 30');let eye=i%3,style=Math.floor(i/6);e.innerHTML='<g fill="currentColor"><rect x="3" y="7" width="24" height="20" rx="'+(3+style*2)+'"/><rect x="'+(5+i%6*3)+'" y="2" width="4" height="8" rx="2"/><rect x="0" y="13" width="30" height="7" rx="3"/></g><rect x="6" y="11" width="18" height="10" rx="4" fill="#101429"/><path stroke="currentColor" stroke-linecap="round" stroke-width="2.5" d="M10 15v'+(1+eye)+' M20 15v'+(1+eye)+'"/><path stroke="#11132c" stroke-width="1.5" d="M'+(10+style)+' 24h'+(10-style*2)+'"/>';return e}
for(let s of ['#p1 .item .avatar','#p53 .avatar'])all(s).forEach((a,i)=>a.replaceChildren(face(i)))
all('button').forEach(b=>{if(!b.title)b.title=b.getAttribute('aria-label')||b.textContent})
all('.groups').forEach(b=>{if(b.closest('section').id!='p0'){b.innerHTML='<button class="group" data-prism-click="go(26)">Semua grup →</button><button class="group" data-prism-click="go(12)">＋ Grup baru</button>'}})
all('.smallnav button,.navlink').forEach(b=>b.addEventListener('click',()=>document.body.classList.remove('drawer')))
return {fold,theme,motionSwitch,face}
}
