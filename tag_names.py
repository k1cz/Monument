# -*- coding: utf-8 -*-
"""Ceske nazvy stitku, ktere zarizeni prideluje fotkam samo (rozpoznavani obrazu mluvi anglicky).

Stitek, ktery tu neni, se zobrazi tak, jak ho vratilo zarizeni.
"""
_TEXT = """
person=člověk; cup=hrnek; chair=židle; car=auto; animal=zvíře; food=jídlo; kitchen=kuchyň; outdoor=venku; outside=venku;
table=stůl; bicycle=kolo; bike=kolo; bottle=láhev; bed=postel; wine glass=sklenice na víno; phone=telefon; telephone=telefon;
television=televize; tv=televize; bowl=miska; ball=míč; umbrella=deštník; bird=pták; bench=lavička; flower=květina;
seashore=pobřeží; cake=dort; boat=loď; dog=pes; frisbee=frisbee; truck=nákladní auto; motorcycle=motorka; backpack=batoh;
swimsuit=plavky; surfboard=surf; remote=ovladač; stage=pódium; handbag=kabelka; purse=kabelka; pizza=pizza;
computer=počítač; beach=pláž; sea=moře; ocean=oceán; airplane=letadlo; tie=kravata; couch=gauč; playground=hřiště;
swing=houpačka; book=kniha; unicycle=jednokolka; valley=údolí; cliff=útes; mountain=hora; donut=kobliha; horse=kůň;
clock=hodiny; analog clock=hodiny; knife=nůž; sandwich=sendvič; glass=sklenice; snorkel=šnorchl; traffic light=semafor;
cow=kráva; skateboard=skateboard; vase=váza; spoon=lžíce; banana=banán; dessert=dezert; fork=vidlička; luggage=zavazadlo;
suitcase=kufr; bear=medvěd; hot dog=párek v rohlíku; elephant=slon; furniture=nábytek; sheep=ovce; store=obchod; train=vlak;
sunglasses=sluneční brýle; sunglass=sluneční brýle; kite=drak; apple=jablko; bus=autobus; keyboard=klávesnice; plate=talíř;
ski=lyže; sleeping bag=spacák; baseball bat=baseballová pálka; bat=pálka; sea lion=lachtan; orange=pomeranč; mouse=myš;
bathtub=vana; fridge=lednice; refrigerator=lednice; toilet=záchod; racket=raketa; sink=umyvadlo; whale=velryba; cat=kočka;
fountain=fontána; towel=ručník; bridge=most; oven=trouba; carrot=mrkev; candle=svíčka; baseball glove=baseballová rukavice;
glove=rukavice; volcano=sopka; bikini=bikiny; microwave=mikrovlnka; catamaran=katamarán; snowboard=snowboard; giraffe=žirafa;
stop sign=stopka; castle=hrad; tent=stan; ape=opice; monkey=opice; balloon=balón; bucket=kbelík; space shuttle=raketoplán;
helmet=helma; minivan=dodávka; palace=palác; dress=šaty; gown=večerní šaty; skirt=sukně; hat=klobouk; coat=kabát;
stingray=rejnok; monitor=monitor; flamingo=plameňák; snowmobile=sněžný skútr; pier=molo; church=kostel; jeans=džíny;
fish=ryba; puzzle=puzzle; albatross=albatros; bow=mašle; jack-o'-lantern=vyřezaná dýně; burger=hamburger;
hamburger=hamburger; baseball=baseball; broccoli=brokolice; taxi=taxi; bow tie=motýlek; t-shirt=tričko; pot=hrnec;
snowplow=sněhový pluh; bakery=pekárna; duck=kachna; library=knihovna; mushroom=houba; barn=stodola; canoe=kánoe;
minibus=minibus; ox=vůl; shoe=bota; boot=bota; wine=víno; lighthouse=maják; seafood=mořské plody; sundial=sluneční hodiny;
uniform=uniforma; bison=bizon; fruit=ovoce; pretzel=preclík; scooter=koloběžka; shark=žralok; burrito=burrito;
dromedary=velbloud; flag=vlajka; snake=had; turtle=želva; ice cream=zmrzlina; suit=oblek; jellyfish=medúza;
binoculars=dalekohled; buffalo=buvol; desk=psací stůl; fox=liška; llama=lama; peacock=páv; seashell=mušle; wok=wok;
basketball=basketbal; marmot=svišť; penguin=tučňák; squirrel=veverka; crab=krab; porcupine=dikobraz; wheel=kolo (součástka);
baguette=bageta; bread=chleba; daisy=sedmikráska; sweatshirt=mikina; zebra=zebra; bookstore=knihkupectví; coffee=káva;
espresso=espresso; goose=husa; broom=koště; butterfly=motýl; lobster=humr; pelican=pelikán; dishwasher=myčka; insect=hmyz;
lizard=ještěrka; macaque=makak; pan=pánev; squash=dýně; wolf=vlk; cannon=dělo; pasta=těstoviny; pig=prase; rabbit=králík;
starfish=hvězdice; bagel=bagel; cock=kohout; cougar=puma; gazelle=gazela; ostrich=pštros; ram=beran; salamander=mlok;
ship=loď (velká); cabbage=zelí; camera=fotoaparát; jeep=džíp; panda=panda; piano=klavír; corn=kukuřice; flute=flétna;
printer=tiskárna; bathroom=koupelna; goat=koza; lion=lev; mosque=mešita; mug=hrnek; lamp=lampa; owl=sova; pineapple=ananas;
strawberry=jahoda; beaver=bobr; pillow=polštář; tiger=tygr; cauliflower=květák; iguana=leguán; leopard=levhart;
necklace=náhrdelník; spider=pavouk; stove=sporák; toaster=topinkovač; zucchini=cuketa; chimpanzee=šimpanz; cucumber=okurka;
guitar=kytara; hamster=křeček; hippopotamus=hroch; ladybug=beruška; newt=čolek; violin=housle; bookcase=knihovna (nábytek);
cheetah=gepard; jaguar=jaguár; pen=pero; pomegranate=granátové jablko; trumpet=trubka; accordion=akordeon; bee=včela;
crocodile=krokodýl; frog=žába; lemon=citron; otter=vydra; pepper=paprika; snail=šnek; chicken=slepice; swan=labuť;
gorilla=gorila; ant=mravenec; dragonfly=vážka; scorpion=štír; baboon=pavián; impala=impala; orangutan=orangutan; sloth=lenochod
"""
TAG_CS = dict(p.strip().split("=", 1) for p in _TEXT.replace("\n", " ").split(";"))
