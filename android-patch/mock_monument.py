#!/usr/bin/env python3
"""Stand-in for Monument's dead cloud (c1 / cloud-api) for first-run verification.
Usage: python mock_monument.py --device 192.168.1.50 --serial 312A12-00000000"""
import argparse, json, re, ssl, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
A=None; DEV={"serial":None}
def dget(p):
    ctx=ssl.create_default_context();ctx.check_hostname=False;ctx.verify_mode=ssl.CERT_NONE
    with urllib.request.urlopen("https://%s:8201%s"%(A.device,p),timeout=8,context=ctx) as r:
        return json.loads(r.read().decode())
def conn():return{"is_accessible":1,"local_ip":A.device,"wan_ip":A.device,"proxy_server":A.device}
def verified():return{"verified":True,"accountStatus":"active",
 "accountUUID":"00000000-0000-0000-0000-000000000000","clientId":0,"cloudApiKey":"mock",
 "isAccessible":1,"localIp":A.device,"wanIp":A.device,"proxyServer":A.device,"secretKey":"",
 "serial":DEV["serial"],"serviceType":"device","signature":"mock","signatureTime":int(time.time()),"userId":1}
ROUTES=[("GET",r"^/v2/user/verified$",lambda m:verified()),
 ("GET",r"^/v2/user/([^/]+)/exists$",lambda m:{"exists":True,"invited":False,"owner":"",
   "sentTo":m.group(1),"serviceType":"device","token":"mock","version":2}),
 ("GET",r"^/v\d+/device/accessinfo$",lambda m:conn()),
 ("POST",r"^/v\d+/request-access$",lambda m:{"queryToken":"mock","sentTo":"mock"}),
 ("GET",r"^/v\d+/isaccessgranted$",lambda m:{"granted":True,"cloudApiKey":"mock","signature":"mock","signatureTime":int(time.time())}),
 ("GET",r"^/v\d+/user/isverified$",lambda m:{"verified":True,"cloudApiKey":"mock"})]
class H(BaseHTTPRequestHandler):
    def h(self,method):
        path=self.path.split("?")[0]; resp={}
        for mm,rx,fn in ROUTES:
            mt=re.match(rx,path)
            if mm==method and mt: resp=fn(mt); break
        else: print("  unknown",method,path)
        print(method,self.path,"->",json.dumps(resp)[:120])
        d=json.dumps(resp).encode(); self.send_response(200)
        self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(d)))
        self.end_headers(); self.wfile.write(d)
    def do_GET(self): self.h("GET")
    def do_POST(self): self.h("POST")
    def log_message(self,*a): pass
if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--device",required=True)
    ap.add_argument("--port",type=int,default=8080); ap.add_argument("--serial",required=True)
    A=ap.parse_args(); DEV["serial"]=A.serial
    try: print("[device]",dget("/v2/device/version"))
    except Exception as e: print("[device] version failed:",e)
    print("Mock listening on 0.0.0.0:%d"%A.port)
    ThreadingHTTPServer(("0.0.0.0",A.port),H).serve_forever()
