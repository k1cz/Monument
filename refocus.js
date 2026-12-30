/* Zalozka Ostrost: preostreni portretu z telefonu. Samsung uklada za fotku i snimek bez rozmazani a hloubkovou mapu (depth_photo.py),
   takze se nic nedomysli: ostra mista jsou skutecne body snimku a rozmazani se spocita znovu podle hloubky.
   Vysledek nahradi podklad uprav (texturu img), puvodni fotka zustane v texture first. Nez s ni zacne pocitat AI, posle se serveru jako zaplata (E.layer). */
Object.assign(EN,{
'Ostrost':'Focus','Klepni na fotce na místo, které má být ostré.':'Tap the place in the photo that should be sharp.','Rozmazání okolí':'Background blur','Všechno ostré':'Everything sharp','Jako z telefonu':'As from the phone',
'Telefon k tomuhle portrétu uložil i snímek bez rozmazání a hloubku, nic se proto nedomýšlí. Nepoužívá AI.':'The phone saved an unblurred picture and the depth with this portrait, so nothing is made up. No AI is used.',
'Ostrost jde měnit jen na fotce bez úprav AI. Nejdřív je vrať.':'Focus can only be changed on a photo without AI edits. Undo them first.','Načítám hloubku fotky':'Loading the depth of the photo','Hloubku fotky se nepodařilo načíst.':'The depth of the photo could not be loaded.',
});
document.head.insertAdjacentHTML('beforeend',`<style>#eStage.aim{cursor:crosshair}
.eAim{position:absolute;width:34px;height:34px;margin:-17px 0 0 -17px;border:2px solid #fff;border-radius:50%;box-shadow:0 0 0 1px #000a,inset 0 0 0 1px #000a;pointer-events:none}</style>`);

const RF_BLUR=50,RF_LONG=1600;    // vychozi rozmazani; delsi strana nahledu pri tazeni posuvniku
/* Barva v linearnim svetle a v alfe polomer rozmazani (body vysledku): kladny = za rovinou ostrosti, zaporny = pred ni.
   Mapa je hrubsi nez fotka, hrany se proto pritahnou k hranam v obraze. */
const RF_COC=ED_HEAD+`uniform float at,gain,most,soft;
void main(){
  vec3 c=texture(img,v).rgb;ivec2 n=textureSize(mask,0);vec2 q=v*vec2(n)-.5;ivec2 b=ivec2(floor(q+.5));float s=0.,w=0.;
  for(int y=-2;y<=2;y++)for(int x=-2;x<=2;x++){ivec2 t=clamp(b+ivec2(x,y),ivec2(0),n-1);vec2 d=vec2(t)-q;vec3 e=textureLod(img,(vec2(t)+.5)/vec2(n),soft).rgb-c;
    float k=exp(-dot(d,d)*.3-dot(e,e)*25.)+1e-6;s+=k*texelFetch(mask,t,0).r;w+=k;}
  float d=s/w*255.-at;o=vec4(pow(c,vec3(2.2)),sign(d)*min(most,gain*max(0.,abs(d)-7.)));
}`;
/* Kazdy bod se rozleje do kruhu podle sve hloubky. Pozadi se nerozleje pres to, co je pred nim, proto kolem postavy neni zare. */
const RF_GATHER=ED_HEAD+`uniform vec2 px;uniform float most,scale;uniform int count;
void main(){
  vec4 p=textureLod(img,v,0.);float rp=abs(p.a)*scale,R=most*scale,N=float(count),turn=6.2831853*fract(52.9829189*fract(dot(floor(gl_FragCoord.xy),vec2(.06711056,.00583715))));
  float own=1./(3.14159*max(rp,.5642)*max(rp,.5642));vec4 s=vec4(p.rgb,1.)*own;
  for(int i=0;i<count;i++){float f=float(i)+.5,t=sqrt(f/N)*R,a=f*2.39996323+turn;vec4 c=textureLod(img,v+px*t*vec2(cos(a),sin(a)),0.);
    float r=abs(c.a)*scale;if(c.a>p.a)r=min(r,rp);
    float w=clamp(r-t+.5,0.,1.)*R*R/(N*max(r*r,.3183));s+=vec4(c.rgb,1.)*w*(1.+.4*step(.99,scale)*smoothstep(.6,1.,dot(c.rgb,vec3(.3,.59,.11))));}
  o=vec4(s.rgb/s.a,p.a);
}`;
const RF_OUT=ED_HEAD+`void main(){o=vec4(pow(clamp(texture(img,v).rgb,0.,1.),vec3(1./2.2)),1.);}`;

/* Spocita preostrenou fotku s delsi stranou nejvys most. Po dlazdicich, aby slabsi karta nezamrzla; vraci generator, na konci vymeni podklad. */
function* rfRun(E,most){
  const P=painter(),{gl}=P,s=P.tex.plain,F=E.focus,k=Math.min(1,most/Math.max(s.w,s.h)),w=Math.round(s.w*k),h=Math.round(s.h*k),long=Math.max(w,h);
  const G=P.rf||(P.rf={coc:P.prog(RF_COC),gather:P.prog(RF_GATHER),out:P.prog(RF_OUT)}),gain=long*.038*(F.blur/50)**1.5/255,top=long*.045;
  // nejvetsi polomer, ktery na fotce opravdu je; zbytecne velky kruh by jen ubiral presnost
  const R=Math.max(1,Math.min(top,gain*Math.max(0,Math.max(E.rf.max-F.d,F.d-E.rf.min)-7)));
  const pass=function*(g,to,from,set){
    P.target(to,w,h);const f=P.tex[to].f;
    for(let y=0;y<h;y+=512)for(let x=0;x<w;x+=512){
      gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.viewport(0,0,w,h);gl.disable(gl.BLEND);gl.enable(gl.SCISSOR_TEST);gl.scissor(x,y,512,512);gl.useProgram(g.p);P.bind(g,0,'img',from);set(g);gl.drawArrays(gl.TRIANGLES,0,3);
      gl.disable(gl.SCISSOR_TEST);gl.bindFramebuffer(gl.FRAMEBUFFER,null);yield;
    }
  };
  const turn=(scale,count)=>g=>{gl.uniform2f(g.u('px'),1/w,1/h);gl.uniform1f(g.u('most'),R);gl.uniform1f(g.u('scale'),scale);gl.uniform1i(g.u('count'),count);};
  yield* pass(G.coc,'rfA','plain',g=>{P.bind(g,1,'mask','depth');gl.uniform1f(g.u('at'),F.d);gl.uniform1f(g.u('gain'),gain);gl.uniform1f(g.u('most'),top);gl.uniform1f(g.u('soft'),Math.max(0,Math.log2(s.w/E.rf.w)-1));});
  let last='rfA';if(F.blur>0){yield* pass(G.gather,'rfB','rfA',turn(1,256));yield* pass(G.gather,'rfA','rfB',turn(.14,48));}
  ptPaint(P,E.faces,false);                 // odlozit se smi jen fotka bez uprav obliceju
  const t=gl.createTexture(),f=gl.createFramebuffer();gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,t);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,w,h,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
  gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);gl.viewport(0,0,w,h);gl.useProgram(G.out.p);P.bind(G.out,0,'img',last);gl.drawArrays(gl.TRIANGLES,0,3);
  gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.deleteFramebuffer(f);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,t);gl.generateMipmap(gl.TEXTURE_2D);P.params(true);
  for(const n of ['rfA','rfB'])P.drop(n);
  if(P.tex.first)P.drop('img');else{P.tex.first=P.tex.img;delete P.tex.img;}
  P.tex.img={t,w,h};P.key='';E.ver++;E.sharp=k===1||most===Infinity;
}
let rfTimer=0;
/* plne rozliseni hned; vola se pred ulozenim a pred vypoctem AI */
function rfFull(E){clearTimeout(rfTimer);if(E.focus&&!E.erased.length&&!E.sharp)for(const _ of rfRun(E,Infinity));}
/* zmena nastaveni: hned mensi nahled, plne rozliseni po chvili klidu a po castech */
function rfTouch(E){
  clearTimeout(rfTimer);E.layer=null;E.sharp=false;if(!E.focus){rfBack();E.ver++;edDraw();return;}
  for(const _ of rfRun(E,RF_LONG));edDraw();
  const F=E.focus,mark=JSON.stringify(F);rfTimer=setTimeout(()=>{
    if(ED!==E||E.focus!==F)return;const run=rfRun(E,Infinity),step=()=>{
      if(ED!==E||E.focus!==F||JSON.stringify(F)!==mark||E.sharp||E.erased.length)return; // mezitim se neco zmenilo
      try{if(run.next().done)edDraw();else rfTimer=setTimeout(step);}catch(e){edSay(t(e.message),'bad');}};step();
  },350);
}
/* vrati fotku tak, jak ji ulozil telefon */
function rfBack(){const P=painter();if(!P.tex.first)return;P.drop('img');P.tex.img=P.tex.first;delete P.tex.first;P.key='';}
function rfForget(E){clearTimeout(rfTimer);Object.assign(E,{focus:null,layer:null,sharp:false});}
/* zaplaty, ze kterych ma AI vyjit: preostrena fotka se serveru posle, az kdyz je potreba */
async function rfKeep(E){
  if(!E.focus)return [];
  if(!E.layer){
    const F=E.focus,mark=JSON.stringify(F);rfFull(E);
    const blob=await edRender(edScene(E,{tune:plainTune(),back:plainBack(),mask:null,frame:{cx:0,cy:0,w:E.W,h:E.H},angle:0,tint:100,ink:false,faces:null}),E.wide,'image/png');
    const d=await edFetch('/api/edit_layer?job='+E.job,blob);
    if(ED===E&&E.focus===F&&JSON.stringify(F)===mark)E.layer=d;
  }
  return E.layer?[E.layer.id]:[];
}

/* ---- hloubka: textury pro kartu, cisla pro klepnuti a odhad, kam ostril telefon ---- */
async function rfLoad(E){
  if(E.rfBusy||E.rf)return;E.rfBusy=true;const turn=E.turn,alive=()=>ED===E&&E.turn===turn;
  try{
    if(!await E.ready||!alive())return;
    const s=await api('/api/edit_status?job='+E.job),get=k=>edImage(E.job,k);
    const plain=await edDecode(await get('plain'),s.rotate,s.wide),depth=await edDecode(await get('depth'),s.rotate);if(!alive())return;
    const w=depth.width,h=depth.height,[cv,g]=edCanvas(w,h);g.drawImage(depth,0,0);const px=g.getImageData(0,0,w,h).data,d=new Uint8Array(w*h);let min=255,max=0;for(let i=0;i<d.length;i++){d[i]=px[4*i];min=Math.min(min,d[i]);max=Math.max(max,d[i]);}
    const P=painter();P.load('plain',plain,true);P.load('depth',depth);
    const light=draw=>{const [c,q]=edCanvas(w,h);draw(q);const a=q.getImageData(0,0,w,h).data,l=new Float32Array(w*h);for(let i=0;i<l.length;i++)l[i]=.3*a[4*i]+.59*a[4*i+1]+.11*a[4*i+2];c.width=1;return l;};
    const a=light(q=>q.drawImage(plain,0,0,w,h)),b=light(q=>P.draw(q,w,h,edScene(E,{tune:plainTune(),back:plainBack(),mask:null,frame:{cx:0,cy:0,w:E.W,h:E.H},angle:0,tint:100,ink:false,faces:null,first:!!P.tex.first})));
    plain.close?.();depth.close?.();
    // kde telefon nerozmazal, tam jsou hrany v obou snimcich stejne silne; nejvic takovych hran ma to, na co se ostrilo
    const all=new Float64Array(256),kept=new Float64Array(256);
    for(let y=1;y<h;y++)for(let x=1;x<w;x++){const i=y*w+x,e=Math.abs(a[i]-a[i-1])+Math.abs(a[i]-a[i-w]);if(e<12)continue;all[d[i]]+=e;kept[d[i]]+=Math.min(e,Math.abs(b[i]-b[i-1])+Math.abs(b[i]-b[i-w]));}
    let at=(min+max)/2,most=-1;for(let v=min;v<=max;v++){let n=0,m=0;for(let u=Math.max(0,v-4);u<=Math.min(255,v+4);u++){n+=all[u];m+=kept[u];}const q=n?m*Math.max(0,m/n-.5):0;if(q>most){most=q;at=v;}}
    E.rf={w,h,d,min,max,at};
  }catch(e){if(alive()){E.rfFailed=true;edSay(t(e.message),'bad');}}
  finally{E.rfBusy=false;if(alive()&&E.tab==='focus')edPanel();}
}
/* hloubka mista: prostredni hodnota z okoli, aby jeden bod na hrane nerozhodl */
function rfDepth(E,p){const {w,h,d}=E.rf,X=Math.round(p.x*w),Y=Math.round(p.y*h),l=[];for(let y=Y-4;y<=Y+4;y++)for(let x=X-4;x<=X+4;x++)if(x>=0&&y>=0&&x<w&&y<h)l.push(d[y*w+x]);return l.sort((a,b)=>a-b)[l.length>>1];}
function rfTap(E,e){
  if(E.tab!=='focus'||!E.rf||E.erased.length||E.cutting||E.saving)return;const p=edSource(E,edAt(E,e));if(p.x<0||p.y<0||p.x>1||p.y>1)return;
  E.focus={x:p.x,y:p.y,d:rfDepth(E,p),blur:E.focus?.blur||RF_BLUR};rfTouch(E);edPanel();edFoot();
}
function rfMark(E){
  $('#eStage').classList.toggle('aim',E.tab==='focus'&&!!E.rf&&!E.erased.length);
  let d=$('.eAim');const F=E.focus,V=E.view;if(E.tab!=='focus'||E.old||F?.x===undefined||!F.blur){d?.remove();return;}
  if(!d){d=document.createElement('div');d.className='eAim';$('#eStage').append(d);}
  const s=Math.sin(rad(E)),c=Math.cos(rad(E)),X=(F.x-.5)*E.W,Y=(F.y-.5)*E.H,x=((X*c-Y*s-V.f.cx)/V.f.w+.5-V.tile[0])/V.tile[2],y=((X*s+Y*c-V.f.cy)/V.f.h+.5-V.tile[1])/V.tile[3];
  d.hidden=x<0||y<0||x>1||y>1;Object.assign(d.style,{left:V.x+x*V.w+'px',top:V.y+y*V.h+'px'});
}
EDIT_TOOLS.splice(2,0,{id:'focus',name:'Ostrost',when:E=>!!E.depth,panel(E,box){
  if(!E.W||!E.full){box.innerHTML='';return;}
  if(E.erased.length){box.innerHTML=`<p>${t('Ostrost jde měnit jen na fotce bez úprav AI. Nejdřív je vrať.')}</p><button id="eBack" ${E.cutting||E.saving?'disabled':''}>${t('Vrátit poslední úpravu AI')}</button>`;$('#eBack').onclick=()=>edUnerase(E);return;}
  if(!E.rf){box.innerHTML=E.rfFailed?`<p>${t('Hloubku fotky se nepodařilo načíst.')}</p><button class="acc" id="eAgain">${t('Zkusit znovu')}</button>`:`<p role="status">${t('Načítám hloubku fotky')}…</p>`;
    if(E.rfFailed)$('#eAgain').onclick=()=>{E.rfFailed=false;edSay('');edPanel();};else rfLoad(E);return;}
  const F=E.focus,all=F?.blur===0,off=E.cutting?'disabled':'';
  box.innerHTML=`<p>${t('Klepni na fotce na místo, které má být ostré.')}</p>`+edSlider('blur','Rozmazání okolí',F?F.blur:RF_BLUR,0)+
    `<div class="opts"><button id="eSharp" class="${all?'on':''}" aria-pressed="${all}" ${off}>${t('Všechno ostré')}</button><button id="ePhone" class="${F?'':'on'}" aria-pressed="${!F}" ${off}>${t('Jako z telefonu')}</button></div>`+
    `<p>${t('Telefon k tomuhle portrétu uložil i snímek bez rozmazání a hloubku, nic se proto nedomýšlí. Nepoužívá AI.')}</p>`;
  const set=blur=>{E.focus={...(E.focus||{d:E.rf.at}),blur};rfTouch(E);};
  edSliders(box,(k,v)=>{set(v);for(const [id,on] of [['#eSharp',!v],['#ePhone',false]]){$(id).classList.toggle('on',on);$(id).setAttribute('aria-pressed',on);}},{blur:RF_BLUR});box.querySelector('[data-s]').disabled=!!E.cutting;
  $('#eSharp').onclick=()=>{set(0);edPanel();edFoot();$('#eSharp')?.focus();};$('#ePhone').onclick=()=>{E.focus=null;rfTouch(E);edPanel();edFoot();$('#ePhone')?.focus();};
}});
