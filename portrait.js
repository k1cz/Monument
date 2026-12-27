/* Zalozka Portret v okne Upravit: zkrasleni obliceje. Nacte se za photo_edit.js.
   Nic se nekresli znovu: model MediaPipe jen najde body obliceje, z nich se udelaji masky a graficka karta v nich upravi puvodni body fotky.
   Tvar obliceje, vek ani rysy se nemeni. Vysledek jde do textury 'img', takze filtry, orez, pozadi i ulozeni funguji beze zmeny.
   Cisla (masky, sigma, vzorce v PT_FACE) jsou v nasobcich sirky obliceje, aby stejny postup slo prenest do mobilu. */
Object.assign(EN,{
'Portrét':'Portrait','Hledám obličeje':'Finding faces','Na fotce jsem nenašel žádný dost velký obličej. Z profilu nebo na fotce naležato ho nemusím poznat.':'I found no face large enough in this photo. I may miss one seen from the side or in a photo lying on its side.','Najít obličeje':'Find faces','Hledat znovu':'Search again',
'Vyber styl a posuvníkem uber nebo přidej. Tvar obličeje se nemění.':'Choose a style and use the slider for more or less. The shape of the face does not change.',
'Vyber obličej tady nebo klepnutím na fotku. Každý se upravuje zvlášť.':'Choose a face here or tap it in the photo. Each one is adjusted separately.','Obličej {0}':'Face {0}',
'Bez úprav':'No changes','Přirozený':'Natural','Svěží':'Fresh','Měkké světlo':'Soft light','Denní líčení':'Day make-up','Večerní':'Evening','Síla':'Strength','Doladit':'Fine-tune','Líčení':'Make-up',
'Vyhlazení pleti':'Smooth skin','Pupínky a zarudnutí':'Spots and redness','Lesklá místa':'Shine','Kruhy pod očima':'Dark circles','Rozjasnit oči':'Brighten eyes','Bělejší zuby':'Whiter teeth','Světlo na obličeji':'Light on the face',
'Rtěnka':'Lipstick','Barva rtěnky':'Lipstick color','Tvářenka':'Blush','Oční stíny a linka':'Eye shadow and liner','Přírodní':'Nude','Růžová rtěnka':'Rose','Korálová':'Coral','Červená rtěnka':'Red','Vínová':'Berry',
'Použít i na ostatní obličeje':'Use on the other faces too','Líčení se na ostatní nepřenese, to přidej každému zvlášť.':'Make-up is not carried over, add it to each face separately.',
'Oči tu nejsou dobře vidět, proto se nemění.':'The eyes are not clearly visible here, so they stay as they are.',
'Nepoužívá AI kartu a fotka počítač neopustí. Poprvé se stáhne malý model na hledání obličejů (10 MB).':'It does not need the AI card and the photo never leaves this computer. The first use downloads a small model that finds faces (10 MB).',
});
document.head.insertAdjacentHTML('beforeend',`<style>
#eFaces{display:flex;flex-wrap:wrap;gap:6px}#eFaces button{padding:0;border-radius:50%;overflow:hidden;width:54px;height:54px;border:2px solid var(--line)}#eFaces button.on{border-color:var(--acc)}#eFaces canvas{display:block;width:100%;height:100%}
#eStyles{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:10px}#eStyles button{padding:0 0 4px;overflow:hidden;font-size:12px;white-space:normal;display:block}#eStyles button.on{border-color:var(--acc);color:var(--acc)}#eStyles canvas{display:block;width:100%;aspect-ratio:1;margin-bottom:3px}
#ePanel summary{cursor:pointer;margin:12px 0 4px}#eLips{display:flex;gap:6px;margin:8px 0}#eLips button{width:30px;height:30px;padding:0;border-radius:50%;border:2px solid var(--line)}#eLips button.on{box-shadow:0 0 0 2px var(--panel),0 0 0 4px var(--acc)}
.eFace{position:absolute;border:2px solid #fff;border-radius:40%;box-shadow:0 0 0 1px #0008;pointer-events:none;opacity:.75}
</style>`);

/* ======================= co jde nastavit ======================= */
const PT_CARE=[['smooth','Vyhlazení pleti'],['spots','Pupínky a zarudnutí'],['shine','Lesklá místa'],['under','Kruhy pod očima'],['eyes','Rozjasnit oči'],['teeth','Bělejší zuby'],['glow','Světlo na obličeji']];
const PT_MAKEUP=[['lips','Rtěnka'],['cheeks','Tvářenka'],['lids','Oční stíny a linka']];
const PT_LIPS=[['#b5655a','Přírodní'],['#c44a6a','Růžová rtěnka'],['#dc5a48','Korálová'],['#b3152a','Červená rtěnka'],['#7d1f3f','Vínová']];
const PT_ZERO={smooth:0,spots:0,shine:0,under:0,eyes:0,teeth:0,glow:0,lips:0,cheeks:0,lids:0};
/* prvni tri styly jsou bez liceni */
const PT_STYLES=[['','Bez úprav',{}],
  ['natural','Přirozený',{smooth:55,spots:80,shine:50,under:50,eyes:30,teeth:45,glow:15}],
  ['fresh','Svěží',{smooth:55,spots:85,shine:60,under:75,eyes:60,teeth:70,glow:40}],
  ['soft','Měkké světlo',{smooth:95,spots:95,shine:90,under:70,eyes:35,teeth:50,glow:75}],
  ['day','Denní líčení',{smooth:65,spots:85,shine:65,under:70,eyes:45,teeth:60,glow:25,lips:50,cheeks:50,lids:30,lip:'#c44a6a'}],
  ['evening','Večerní',{smooth:75,spots:90,shine:75,under:75,eyes:60,teeth:65,glow:20,lips:85,cheeks:60,lids:80,lip:'#b3152a'}]];
const ptPlain=()=>({style:'',k:70,...PT_ZERO,lip:PT_LIPS[1][0]});
const ptOn=v=>v.k>0&&Object.keys(PT_ZERO).some(k=>v[k]>0);

/* ======================= body obliceje (cisla bodu MediaPipe, 478 bodu) ======================= */
const PT={
  oval:[10,338,297,332,284,251,389,356,454,323,361,288,397,365,379,378,400,377,152,148,176,149,150,136,172,58,132,93,234,127,162,21,54,103,67,109],
  lipOut:[61,146,91,181,84,17,314,405,321,375,291,409,270,269,267,0,37,39,40,185],lipIn:[78,95,88,178,87,14,317,402,318,324,308,415,310,311,312,13,82,81,80,191],
  eye:[[33,7,163,144,145,153,154,155,133,173,157,158,159,160,161,246],[263,249,390,373,374,380,381,382,362,398,384,385,386,387,388,466]],
  brow:[[70,63,105,66,107,55,65,52,53,46],[300,293,334,296,336,285,295,282,283,276]],
  under:[[25,110,24,23,22,26,112,243,244,233,232,231,230,229,228,31],[255,339,254,253,252,256,341,463,464,453,452,451,450,449,448,261]],
  lid:[[33,246,161,160,159,158,157,173,133],[263,466,388,387,386,385,384,398,362]],                // horni vicko od vnejsiho koutku
  crease:[[226,247,30,29,27,28,56,190,243],[446,467,260,259,257,258,286,414,463]],arch:[[226,225,224,223,222,221,221,189,243],[446,445,444,443,442,441,441,413,463]],
  iris:[[468,469,470,471,472],[473,474,475,476,477]],cheek:[[50,205],[280,425]]};
const ptMid=(a,b,k=.5)=>[a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k],ptFar=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
/* sirka obliceje; z profilu je uzky, proto se hlida i vyska */
const ptWidth=q=>Math.max(ptFar(q(234),q(454)),.72*ptFar(q(10),q(152)));

/* Ctyri obrazky masek (r, g, b) pro oblicej; q(i) = bod v bodech masky, fw = sirka obliceje v bodech masky.
   0: rty, vnitrek ust, otevrene oko   1: plet, pod okem, ocni stin   2: tvarenka, cely oblicej, -   3: duhovka, linka, - */
function ptMasks(q,fw,w,h){
  const make=()=>{const c=document.createElement('canvas');c.width=w;c.height=h;const g=c.getContext('2d');g.fillStyle='#000';g.fillRect(0,0,w,h);return [c,g];};
  const path=(g,pts)=>{g.beginPath();pts.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();},poly=(g,ids,c,op='lighter',grow=0)=>{g.globalCompositeOperation=op;g.fillStyle=g.strokeStyle=c;path(g,ids.map(i=>Array.isArray(i)?i:q(i)));g.fill();if(grow){g.lineJoin='round';g.lineWidth=2*grow*fw;g.stroke();}};
  const R='#f00',G='#0f0',B='#00f',noR='#0ff',[a,ga]=make(),[b,gb]=make(),[c,gc]=make(),[d,gd]=make();
  poly(ga,PT.lipOut,R);poly(ga,PT.lipIn,noR,'multiply');poly(ga,PT.lipIn,G);for(const e of PT.eye)poly(ga,e,B);
  poly(gb,PT.oval,R);for(const e of PT.eye)poly(gb,e,noR,'multiply',.012);for(const e of PT.brow)poly(gb,e,noR,'multiply',.006);poly(gb,PT.lipOut,noR,'multiply',.012);
  const size=PT.eye.map(e=>ptFar(q(e[0]),q(e[8])));
  for(const s of [0,1]){
    if(size[s]<.5*size[1-s])continue;                           // odvracena strana z polovicniho profilu, body tam lezi na nose
    poly(gb,PT.under[s],G);
    const lid=PT.lid[s].map(q),top=PT.crease[s].map((i,n)=>ptMid(q(i),q(PT.arch[s][n]),.45));poly(gb,[...lid,...top.reverse()],B);
    // tvarenka: elipsa sikmo od jablicka tvare ke spanku
    const m=ptMid(q(PT.cheek[s][0]),q(PT.cheek[s][1]),.25),t=q(s?454:234),far=ptFar(m,t);gc.save();gc.globalCompositeOperation='lighter';gc.translate(m[0],m[1]);gc.rotate(Math.atan2(t[1]-m[1],t[0]-m[0]));gc.fillStyle=R;gc.beginPath();gc.ellipse(far*.12,0,Math.min(.12*fw,far*.62),.062*fw,0,0,7);gc.fill();gc.restore();
    // duhovka jen uvnitr otevreneho oka
    const i=PT.iris[s],o=q(i[0]),r=(ptFar(q(i[1]),q(i[3]))+ptFar(q(i[2]),q(i[4])))/4;gd.save();path(gd,PT.eye[s].map(q));gd.clip();gd.globalCompositeOperation='lighter';gd.fillStyle=R;gd.beginPath();gd.arc(o[0],o[1],r,0,7);gd.fill();gd.restore();
    // linka: od vnitrniho koutku k vnejsimu sili a kousek ho pretahne
    const mid=ptMid(q(PT.eye[s][0]),q(PT.eye[s][8])),out=lid.map((p,n)=>{const l=ptFar(p,mid)||1,z=.013*fw*(1-n/8)**.6;return [p[0]+(p[0]-mid[0])/l*z*.5,p[1]+(p[1]-mid[1])/l*z];});
    const wing=[lid[0][0]+(lid[0][0]-mid[0])*.16+(out[2][0]-lid[2][0]),lid[0][1]+(lid[0][1]-mid[1])*.16+(out[2][1]-lid[2][1])*1.6];poly(gd,[...lid,...out.slice(1).reverse(),wing],G);
  }
  poly(gc,PT.oval,G);
  return [a,b,c,d];
}

/* ======================= vypocet na karte ======================= */
const PT_GAUSS=ED_HEAD+`uniform vec2 dir;uniform float sigma;
void main(){int r=int(ceil(2.6*sigma));vec4 s=vec4(0.);float n=0.;for(int i=-r;i<=r;i++){float w=exp(-.5*float(i*i)/(sigma*sigma));s+=w*texture(img,v+dir*float(i));n+=w;}o=s/n;}`;
/* plet krat maska; druhy obrazek drzi druhou mocninu jasu, z ni se pozna, kde je hrana */
const PT_PACK=ED_HEAD+`uniform float sq;
void main(){vec3 c=texture(img,v).rgb;float m=texture(mask,v).r;if(sq>.5){float l=dot(c,vec3(.299,.587,.114));o=vec4(l*l*m,0.,0.,1.);}else o=vec4(c*m,m);}`;
/* vyhlazeni, ktere necha hrany (vousy, obruby bryli, vyrazne rysy): guided filter */
const PT_GUIDE=ED_HEAD+`uniform sampler2D mean,sqr;
void main(){vec4 a=texture(mean,v);vec3 l=texture(img,v).rgb;if(a.a<.02){o=vec4(l,1.);return;}vec3 m=a.rgb/a.a;float y=dot(m,vec3(.299,.587,.114)),var=max(0.,texture(sqr,v).r/a.a-y*y),e=.06*y+.006;float k=var/(var+e*e);o=vec4(mix(m,l,k*k*(3.-2.*k)),1.);}`;
/* cur = fotka v plnem rozliseni, low = jemne rozmazana (pory v ni nejsou), smo = vyhlazena, bro = siroky prumer pleti */
const PT_FACE=ED_HEAD+`uniform sampler2D low,smo,bro,m0,m1,m2,m3;uniform vec3 skin,lip;uniform vec4 a,b;uniform vec2 c2;uniform float lipY;uniform bool gray;
float luma(vec3 c){return dot(c,vec3(.299,.587,.114));}
float red(vec3 c){return (c.r-.5*(c.g+c.b))/max(luma(c),.04);}
vec3 lit(vec3 c,float y){return c*(y/max(luma(c),.004));}
void main(){
  vec3 c=texture(img,v).rgb,L=texture(low,v).rgb,S=texture(smo,v).rgb;vec4 q=texture(bro,v);vec3 B=q.a>.02?q.rgb/q.a:L;
  vec3 f=texture(m0,v).rgb,g=texture(m1,v).rgb,h=texture(m2,v).rgb,e=texture(m3,v).rgb;
  float yL=luma(L),yB=luma(B),yS=luma(skin),hair=smoothstep(.45,.75,yL/max(yB,.02)),k=g.r*hair;
  vec3 r=c;
  // plet: ubyva stredne velka struktura, pory (c-L) zustanou skoro cele
  r+=k*a.x*((S-L)-.22*(c-L));
  r+=k*a.x*.3*(lit(B,yL)-L)*smoothstep(.0,.5,q.a);
  // pupinky a zarudnuti: mista cervenejsi nez okoli
  float w=k*a.y*smoothstep(.05,.2,red(L)-red(B))*smoothstep(.55,.72,yL/max(yB,.02));
  r+=w*(mix(lit(B,yL),B,.6)-L)*.9;
  // lesk: svetla mista, ktera ztratila barvu pleti
  float x=yL/max(yB,.02)-1.08,s=k*a.z*smoothstep(0.,.3,x);
  r=mix(r,lit(mix(r,B,.55),max(luma(r)-.62*(yL-1.08*yB),0.)),s);
  // pod ocima: jas a odstin smerem k tvari, tmave obruby bryli se vynechaji
  float yU=luma(mix(L,S,.5)),up=clamp(yS*.97-yU,0.,.14),z=g.g*a.w*smoothstep(.42,.62,yL/yS);
  r+=z*(.75*up*skin/max(yS,.05)+.35*(lit(skin,yL)-L));
  // svetlo na obliceji
  float y1=luma(r),y2=1.-pow(1.-min(y1,1.),1.34);r=mix(r,mix(lit(r,y2),r+y2-y1,.35),h.g*b.z*.8*(1.-smoothstep(.72,.98,y1)*.8));
  // oci: belmo min zlute a svetlejsi, duhovka svetlejsi a kontrastnejsi
  float yr=luma(r),white=f.b*(1.-e.r)*smoothstep(.3,.62,yr/max(yS,.2));
  r=mix(r,mix(r,vec3(yr),.5)*1.16,white*b.x);
  r=mix(r,clamp((mix(vec3(yr),r,1.2)-.12)*1.12+.12+.55*yr*(1.-yr)*smoothstep(.08,.3,yr),0.,1.),e.r*b.x*.65);
  // zuby: jen svetla a malo cervena mista uvnitr ust
  float tooth=f.g*smoothstep(.42,.68,yL/max(yS,.25))*(1.-smoothstep(.3,.62,red(L)));yr=luma(r);
  r=mix(r,mix(r,vec3(yr),.62)*1.1+vec3(0.,0.,.008),tooth*b.y);
  // liceni barvi, stin a kresba kuze pod nim zustavaji
  yr=luma(r);float rel=yr/max(lipY,.05);
  r=mix(r,clamp(lip*clamp(yS/.68,.45,1.1)*pow(rel,.9)+.3*smoothstep(1.25,1.9,rel),0.,1.),f.r*b.w*.8);
  vec3 blush=vec3(.86,.36,.38);yr=luma(r);r=mix(r,mix(lit(blush,yr),r*blush/max(max(blush.r,blush.g),.01),.35),h.r*c2.x*.42*hair);
  yr=luma(r);r=mix(r,mix(r*vec3(.60,.47,.47),lit(vec3(.55,.36,.34),yr*.72),.4),g.b*(1.-f.b)*c2.y*.62);
  r=mix(r,r*vec3(.16,.13,.13),e.g*min(1.,c2.y*1.15));
  if(gray)r=vec3(luma(r));
  o=vec4(clamp(r,0.,1.),1.);
}`;
/* Prida do kresleni vrstvu s obliceji. faces = [{q, v, skin, gray, noEyes}], q = body v podilech fotky. on=false vrati puvodni fotku. */
function ptPaint(P,faces,on){
  const {gl}=P,I=P.tex.img;if(!I)return;
  const act=on&&faces?faces.filter(f=>ptOn(f.v)):[],key=JSON.stringify(act.map(f=>[faces.indexOf(f),f.v]));
  const fresh=P.ptFor!==I.t;                                  // jina fotka: ulozene puvodni kousky uz neplati
  if(!act.length&&(fresh||!P.ptDirty)||!fresh&&P.ptFaces===faces&&P.ptKey===key)return;
  const G=P.pt||(P.pt={gauss:P.prog(PT_GAUSS),pack:P.prog(PT_PACK),guide:P.prog(PT_GUIDE),face:P.prog(PT_FACE),fb:gl.createFramebuffer()});
  const quad=(g,set)=>{gl.useProgram(g.p);set(g);gl.drawArrays(gl.TRIANGLES,0,3);},hook=()=>{gl.bindFramebuffer(gl.FRAMEBUFFER,G.fb);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,I.t,0);};
  const gauss=(from,to,w,h,sg)=>{sg=Math.max(.5,sg);const run=(a,b,x,y)=>{P.target(b,w,h);quad(G.gauss,g=>{P.bind(g,0,'img',a);gl.uniform2f(g.u('dir'),x,y);gl.uniform1f(g.u('sigma'),sg);});};run(from,'ptTmp',1/w,0);run('ptTmp',to,0,1/h);P.drop('ptTmp');};
  const grab=(name,b,mip)=>{hook();P.drop(name);const t=gl.createTexture();gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,t);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,b.w,b.h,0,gl.RGBA,gl.UNSIGNED_BYTE,null);gl.copyTexSubImage2D(gl.TEXTURE_2D,0,0,0,b.x,b.y,b.w,b.h);if(mip)gl.generateMipmap(gl.TEXTURE_2D);P.params(mip);P.tex[name]={t,w:b.w,h:b.h};};
  const mine=()=>Object.keys(P.tex).filter(n=>/^pt\d/.test(n));
  // nejdriv vsude puvodni body, pak uprava odznova
  if(P.ptDirty&&!fresh){for(const [n,b] of P.ptBoxes){gl.bindFramebuffer(gl.FRAMEBUFFER,G.fb);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,P.tex[`pt${n}raw`].t,0);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,I.t);gl.copyTexSubImage2D(gl.TEXTURE_2D,0,b.x,b.y,0,0,b.w,b.h);}}
  P.ptDirty=false;
  if(fresh||faces&&P.ptFaces!==faces){mine().forEach(P.drop);P.ptBoxes=new Map();P.ptFaces=faces;}
  P.ptFor=I.t;P.ptKey=key;P.key='';
  // vsechny kousky se berou drive, nez se cokoli prekresli: sousedni obliceje se mohou prekryvat
  for(const f of act){const n=faces.indexOf(f);if(P.ptBoxes.has(n))continue;
    const X=f.q.map(p=>p[0]*I.w),Y=f.q.map(p=>p[1]*I.h),fw=ptWidth(i=>[X[i],Y[i]]),pad=.22*fw,x=Math.max(0,Math.floor(Math.min(...X)-pad)),y=Math.max(0,Math.floor(Math.min(...Y)-pad));
    const b={x,y,w:Math.min(I.w,Math.ceil(Math.max(...X)+pad))-x,h:Math.min(I.h,Math.ceil(Math.max(...Y)+pad))-y,fw};if(b.w<8||b.h<8)continue;P.ptBoxes.set(n,b);grab(`pt${n}raw`,b,true);}
  gl.disable(gl.BLEND);
  for(const f of act){
    const n=faces.indexOf(f),b=P.ptBoxes.get(n),N=s=>`pt${n}${s}`;if(!b)continue;
    if(!P.tex[N('low')]){
      const z=Math.min(1,1024/Math.max(b.w,b.h)),w=Math.max(4,Math.round(b.w*z)),h=Math.max(4,Math.round(b.h*z)),fw=b.fw*z,q=i=>[(f.q[i][0]*I.w-b.x)*w/b.w,(f.q[i][1]*I.h-b.y)*h/b.h];
      ptMasks(q,fw,w,h).forEach((c,i)=>{P.load('ptMask',c);gauss('ptMask',N('m'+i),w,h,fw*[.005,.016,.045,.0028][i]);P.drop('ptMask');});
      gauss(N('raw'),N('low'),w,h,.0045*fw);
      const pack=(to,sq)=>{P.target(to,w,h);quad(G.pack,g=>{P.bind(g,0,'img',N('low'));P.bind(g,1,'mask',N('m1'));gl.uniform1f(g.u('sq'),sq);});};
      pack('ptA',0);pack('ptQ',1);gauss('ptA','ptMean',w,h,.024*fw);gauss('ptQ','ptSqr',w,h,.024*fw);
      P.target(N('smo'),w,h);quad(G.guide,g=>{P.bind(g,0,'img',N('low'));P.bind(g,1,'mean','ptMean');P.bind(g,2,'sqr','ptSqr');});
      const s=Math.min(1,160/fw),W=Math.max(4,Math.round(w*s)),H=Math.max(4,Math.round(h*s));gauss('ptMean',N('bro'),W,H,.06*fw*s);
      for(const x of ['ptA','ptQ','ptMean','ptSqr'])P.drop(x);
    }
    grab('ptCur',b);hook();gl.viewport(b.x,b.y,b.w,b.h);
    quad(G.face,g=>{['img','low','smo','bro','m0','m1','m2','m3'].forEach((u,i)=>P.bind(g,i,u,u==='img'?'ptCur':N(u)));
      const V=f.v,a=k=>(f.noEyes&&['under','eyes','lids'].includes(k)?0:V[k])*V.k/1e4;
      gl.uniform4f(g.u('a'),a('smooth'),a('spots'),a('shine'),a('under'));gl.uniform4f(g.u('b'),a('eyes'),a('teeth'),a('glow'),a('lips'));gl.uniform2f(g.u('c2'),a('cheeks'),a('lids'));
      gl.uniform3f(g.u('skin'),...f.skin);gl.uniform1f(g.u('lipY'),f.lipY);gl.uniform3f(g.u('lip'),...[1,3,5].map(i=>parseInt(V.lip.slice(i,i+2),16)/255));gl.uniform1i(g.u('gray'),f.gray?1:0);});
    P.drop('ptCur');P.ptDirty=true;
  }
  gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,I.t);gl.generateMipmap(gl.TEXTURE_2D);
}

/* ======================= hledani obliceju ======================= */
let PT_MODEL=null;
function ptModel(){
  return PT_MODEL=PT_MODEL||(async()=>{await api('/api/face_model',{});const at='/api/face_model/',mp=await import(at+'vision_bundle.mjs');
    return mp.FaceLandmarker.createFromOptions({wasmLoaderPath:at+'vision_wasm_internal.js',wasmBinaryPath:at+'vision_wasm_internal.wasm'},{baseOptions:{modelAssetPath:at+'face_landmarker.task',delegate:'CPU'},numFaces:8,outputFaceBlendshapes:true});
  })().catch(e=>{PT_MODEL=null;throw e;});
}
/* Model vidi jen obliceje, ktere zabiraji aspon desetinu obrazku. Proto se hleda v cele fotce i v jejich castech a kazdy nalez se zpresni na vyrezu. */
async function ptSearch(E,alive){
  const lm=await ptModel(),W=E.W,H=E.H,found=[];const cv=document.createElement('canvas'),g=cv.getContext('2d',{colorSpace:E.wide?'display-p3':'srgb',willReadFrequently:true});
  const look=(x,y,w,h,most)=>{const k=Math.min(1,most/Math.max(w,h));cv.width=Math.max(8,Math.round(w*k));cv.height=Math.max(8,Math.round(h*k));
    painter().draw(g,cv.width,cv.height,{tune:plainTune(),back:plainBack(),mask:null,ver:E.ver,frame:{cx:x+w/2-W/2,cy:y+h/2-H/2,w,h},angle:0,W,H,show:false,tint:100,ink:false});
    const r=lm.detect(cv);return r.faceLandmarks.map((p,i)=>({q:p.map(c=>[(x+c.x*w)/W,(y+c.y*h)/H]),blink:Object.fromEntries((r.faceBlendshapes[i]?.categories||[]).map(c=>[c.categoryName,c.score]))}));};
  const box=q=>{const X=q.map(p=>p[0]*W),Y=q.map(p=>p[1]*H),a=Math.min(...X),b=Math.min(...Y),w=Math.max(...X)-a,h=Math.max(...Y)-b;return {x:a+w/2,y:b+h/2,s:Math.max(w,h)};};
  const same=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y)<.45*Math.max(a.s,b.s);
  for(const [n,size] of [[1,1],[2,.6],[4,.32]]){
    for(let j=0;j<n;j++)for(let i=0;i<n;i++){
      await edWait(0);if(!alive())return null;const w=W*size,h=H*size,x=n>1?i*(W-w)/(n-1):0,y=n>1?j*(H-h)/(n-1):0;
      for(const f of look(x,y,w,h,1024)){
        const b=box(f.q);if(b.s<48||found.some(o=>same(o.b,b)))continue;
        const near=(b,k)=>{const s=b.s*k;return look(b.x-s/2,b.y-s/2,s,s,896).map(o=>({...o,b:box(o.q)})).filter(o=>same(o.b,b)&&o.b.s>.5*b.s).sort((o,p)=>ptFar([o.b.x,o.b.y],[b.x,b.y])-ptFar([p.b.x,p.b.y],[b.x,b.y]))[0];};
        // na uchu nebo vzoru vyjde z jineho vyrezu pokazde neco jineho, na obliceji skoro totez
        const best=near(b,1.9),twin=best&&near(best.b,1.6);if(!twin)continue;
        best.off=best.q.reduce((n,p,i)=>n+Math.hypot((p[0]-twin.q[i][0])*W,(p[1]-twin.q[i][1])*H),0)/best.q.length/best.b.s;
        if(best.off<.035&&!found.some(o=>same(o.b,best.b)))found.push(best);
      }
    }
  }
  const list=found.sort((a,b)=>b.b.s-a.b.s).slice(0,16).sort((a,b)=>a.b.x-b.b.x);
  for(const f of list){ // barva pleti z tvari a jestli jsou videt oci (slunecni bryle)
    const s=f.b.s*1.2,x=f.b.x-s/2,y=f.b.y-s/2;look(x,y,s,s,256);const px=g.getImageData(0,0,cv.width,cv.height).data,fw=ptWidth(i=>[f.q[i][0]*W,f.q[i][1]*H])*cv.width/s;
    const at=(i,r)=>{const u=Math.round((f.q[i][0]*W-x)/s*cv.width),v=Math.round((f.q[i][1]*H-y)/s*cv.height),m=[0,0,0];let n=0;r=Math.max(1,Math.round(r*fw));
      for(let b=Math.max(0,v-r);b<=Math.min(cv.height-1,v+r);b++)for(let a=Math.max(0,u-r);a<=Math.min(cv.width-1,u+r);a++){const k=4*(b*cv.width+a);if(px[k+3]<250)continue;for(let c=0;c<3;c++)m[c]+=px[k+c]/255;n++;}return m.map(c=>c/Math.max(1,n));};
    const l=c=>.299*c[0]+.587*c[1]+.114*c[2],sides=[at(50,.05),at(280,.05)].sort((a,b)=>l(b)-l(a));
    f.skin=l(sides[1])>.72*l(sides[0])?sides[0].map((c,i)=>(c+sides[1][i])/2):sides[0];
    const eye=[[230,27,23],[450,257,253]].map(e=>{const c=e.map(i=>at(i,.02)).reduce((a,b)=>a.map((v,i)=>v+b[i]/3),[0,0,0]);return [l(c)/Math.max(.02,l(f.skin)),(c[0]/Math.max(.01,c[1])-1)/Math.max(.05,f.skin[0]/f.skin[1]-1)];});
    f.eye=eye;f.lipY=[17,0,84,314].map(i=>{const [a,b]=i===0?[0,13]:[i,i===17?14:i===84?87:317];const q=f.q[478]=ptMid(f.q[a],f.q[b]);const v=l(at(478,.012));f.q.length=478;return v;}).reduce((a,b)=>a+b)/4;f.noEyes=(eye[0][0]+eye[1][0])/2<.65&&(eye[0][1]+eye[1][1])/2<.9;   // tmave a bez barvy pleti
    f.gray=Math.max(...f.skin)-Math.min(...f.skin)<.02;f.v=ptPlain();
  }
  cv.width=cv.height=1;return list;
}
/* again = fotka se pod upravami zmenila (guma, prekresleni): nastaveni se prenese na oblicej na stejnem miste */
async function ptFind(E,again){
  if(E.ptBusy)return;const turn=E.turn,alive=()=>ED===E&&E.turn===turn;E.ptBusy=true;if(!again){edPanel();}
  try{
    if(!await E.ready||!alive())return;const old=E.faces||[];
    ptPaint(painter(),E.faces,false);E.cutting=true;edFoot();
    const l=await ptSearch(E,alive);if(!l)return;
    for(const f of l){const o=old.find(o=>Math.hypot(o.b.x-f.b.x,o.b.y-f.b.y)<.4*f.b.s);if(o)f.v=o.v;}
    E.faces=l;E.face=edClamp(E.face||0,0,Math.max(0,l.length-1));if(!again)E.face=l.reduce((m,f,i)=>f.b.s>l[m].b.s?i:m,0);
  }catch(e){if(alive())edSay(t(e.message),'bad');E.ptFailed=true;}
  finally{E.ptBusy=false;if(alive()){E.cutting=false;edPanel();edFoot();edDraw();}}
}

/* ======================= panel ======================= */
/* ctverec kolem obliceje ve fotce, pro nahledy */
const ptFrame=(E,f,k=1.35)=>({cx:f.b.x-E.W/2,cy:f.b.y-E.H/2,w:f.b.s*k,h:f.b.s*k});
let ptThumbT=0;
function ptThumbs(){clearTimeout(ptThumbT);ptThumbT=setTimeout(()=>{
  const E=ED;if(!E?.W||E.tab!=='face'||!E.faces?.length||E.saving)return;const f=E.faces[E.face],mine=f.v;
  const draw=(cv,o)=>painter().draw(cv.getContext('2d'),cv.width,cv.height,edScene(E,{back:plainBack(),frame:ptFrame(E,o),angle:0,ink:false}));
  document.querySelectorAll('#eFaces canvas').forEach((cv,i)=>E.faces[i]&&draw(cv,E.faces[i]));
  try{document.querySelectorAll('#eStyles [data-y]').forEach(b=>{f.v={...ptPlain(),...PT_STYLES.find(s=>s[0]===b.dataset.y)[2],k:85};draw(b.firstElementChild,f);});}finally{f.v=mine;}
  edDraw();
},80);}
function ptPick(E,i){if(!E.faces?.[i]||E.face===i)return;E.face=i;edPanel();edDraw();}
/* klepnuti do fotky vybere oblicej pod nim */
function ptTap(E,e){if(E.tab!=='face'||!E.faces)return;const p=edSource(E,edAt(E,e)),i=E.faces.findIndex(f=>Math.hypot(p.x*E.W-f.b.x,p.y*E.H-f.b.y)<.6*f.b.s);if(i>=0)ptPick(E,i);}
/* krouzek kolem vybraneho obliceje, jen kdyz je jich vic */
function ptMark(E){
  let d=$('.eFace');const f=E.faces?.[E.face],V=E.view;if(E.tab!=='face'||E.old||!f||E.faces.length<2){d?.remove();return;}
  if(!d){d=document.createElement('div');d.className='eFace';$('#eStage').append(d);}
  const s=Math.sin(rad(E)),c=Math.cos(rad(E)),X=f.b.x-E.W/2,Y=f.b.y-E.H/2,k=V.w/(V.tile[2]*V.f.w),r=f.b.s*1.2*k;
  const x=V.x+((X*c-Y*s-V.f.cx)/V.f.w+.5-V.tile[0])/V.tile[2]*V.w,y=V.y+((X*s+Y*c-V.f.cy)/V.f.h+.5-V.tile[1])/V.tile[3]*V.h;Object.assign(d.style,{left:x-r/2+'px',top:y-r/2+'px',width:r+'px',height:r+'px'});
}
EDIT_TOOLS.splice(1,0,{id:'face',name:'Portrét',panel(E,box){
  if(!E.W||!E.full){box.innerHTML='';return;}
  if(!E.faces){
    box.innerHTML=E.ptBusy?`<p role="status">${t('Hledám obličeje')}…</p><p>${t('Nepoužívá AI kartu a fotka počítač neopustí. Poprvé se stáhne malý model na hledání obličejů (10 MB).')}</p>`:`<button class="acc" id="eGo">${t('Najít obličeje')}</button>`;
    if(!E.ptBusy){if(!E.ptFailed&&!E.cutting)setTimeout(()=>ED===E&&E.tab==='face'&&!E.faces&&ptFind(E));$('#eGo').disabled=!!E.cutting;$('#eGo').onclick=()=>{E.ptFailed=false;edSay('');ptFind(E);};}
    return;
  }
  if(!E.faces.length){box.innerHTML=`<p>${t('Na fotce jsem nenašel žádný dost velký obličej. Z profilu nebo na fotce naležato ho nemusím poznat.')}</p>`;return;}
  const f=E.faces[E.face],V=f.v,many=E.faces.length>1,change=()=>{V.style=PT_STYLES.some(([k,,s])=>k===V.style&&Object.keys(PT_ZERO).every(n=>V[n]===(s[n]||0)))?V.style:null;};
  box.innerHTML=(many?`<p>${t('Vyber obličej tady nebo klepnutím na fotku. Každý se upravuje zvlášť.')}</p><div id="eFaces">${E.faces.map((_,i)=>`<button data-f="${i}" class="${i===E.face?'on':''}" aria-pressed="${i===E.face}" aria-label="${esc(tf('Obličej {0}',i+1))}"><canvas width="96" height="96"></canvas></button>`).join('')}</div>`:'')+
    `<div id="eStyles">${PT_STYLES.map(([k,n])=>`<button data-y="${k}" class="${V.style===k?'on':''}" aria-pressed="${V.style===k}"><canvas width="180" height="180"></canvas>${t(n)}</button>`).join('')}</div>`+
    (ptOn({...V,k:1})?edSlider('k','Síla',V.k,0):'')+(many&&ptOn(V)?`<button id="eAll">${t('Použít i na ostatní obličeje')}</button><p>${t('Líčení se na ostatní nepřenese, to přidej každému zvlášť.')}</p>`:'')+
    (f.noEyes?`<p>${t('Oči tu nejsou dobře vidět, proto se nemění.')}</p>`:'')+
    `<details id="eFine" ${E.fine?'open':''}><summary>${t('Doladit')}</summary>${PT_CARE.map(([k,n])=>edSlider(k,n,V[k],0)).join('')}<h3>${t('Líčení')}</h3>${PT_MAKEUP.map(([k,n])=>edSlider(k,n,V[k],0)+(k==='lips'?`<div id="eLips" role="group" aria-label="${t('Barva rtěnky')}">${PT_LIPS.map(([c,m])=>`<button data-c="${c}" class="${V.lip===c?'on':''}" aria-pressed="${V.lip===c}" aria-label="${t(m)}" title="${t(m)}" style="background:${c}"></button>`).join('')}</div>`:'')).join('')}</details>`+
    `<p>${t('Vyber styl a posuvníkem uber nebo přidej. Tvar obličeje se nemění.')}</p>`;
  box.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{ptPick(E,+b.dataset.f);box.querySelector(`[data-f="${b.dataset.f}"]`)?.focus();});
  box.querySelectorAll('[data-y]').forEach(b=>b.onclick=()=>{const s=PT_STYLES.find(x=>x[0]===b.dataset.y);Object.assign(V,PT_ZERO,s[2],{style:s[0],k:V.k||70});edPanel();edFoot();edDraw();$('#ePanel').querySelector(`[data-y="${s[0]}"]`)?.focus();});
  box.querySelectorAll('[data-c]').forEach(b=>b.onclick=()=>{V.lip=b.dataset.c;if(!V.lips)V.lips=60;change();edPanel();edFoot();edDraw();$('#ePanel').querySelector(`[data-c="${V.lip}"]`)?.focus();});
  $('#eFine').ontoggle=e=>{E.fine=e.target.open;};
  if($('#eAll'))$('#eAll').onclick=()=>{const bare=Object.fromEntries(PT_MAKEUP.map(([k])=>[k,0]));for(const o of E.faces)if(o!==f)o.v={...V,...bare,style:PT_MAKEUP.some(([k])=>V[k])?null:V.style};ptThumbs();edPanel();edFoot();edDraw();};
  edSliders(box,(k,v)=>{V[k]=v;change();},{k:70});ptThumbs();
}});
