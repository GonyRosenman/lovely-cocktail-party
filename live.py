"""Lovely Cocktail Party loopback application. No raw microphone data is written to disk."""
import asyncio, argparse, json, sqlite3, logging, webbrowser, signal
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from live_room import Room,wav,read,ROOT
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.http11 import Response
from websockets.datastructures import Headers
from http import HTTPStatus

WEB=ROOT/'web'
# Static GET requests intentionally return normal HTTP responses instead of 101.
def log_unexpected(record):
    exc=record.exc_info and record.exc_info[1]
    return not (isinstance(exc,InvalidStatus) and exc.response.status_code in (200,403,404))
log=logging.getLogger('voicelab.local')
log.addFilter(log_unexpected)
pages={'/':('index.html','text/html; charset=utf-8'),'/live.css':('live.css','text/css; charset=utf-8'),
       '/live.js':('live.js','text/javascript; charset=utf-8'),'/capture.js':('capture.js','text/javascript; charset=utf-8'),
       '/mark.svg':('mark.svg','image/svg+xml')}

async def run(port,db,open_page):
    address='127.0.0.1:'+str(port)
    site='http://'+address
    def http(connection,req):
        if req.headers.get_all('Host')!=[address]:return connection.respond(HTTPStatus.FORBIDDEN,'Forbidden')
        path=req.path.split('?')[0]
        if path=='/events' and req.headers.get_all('Origin')==[site]:return None
        if path=='/sample.wav':content,mime=wav(read(ROOT/'demo/session.flac')),'audio/wav'
        elif path=='/health':content,mime=b'voicelab-local-v1','text/plain'
        elif path in pages:
            filename,mime=pages[path]
            content=(WEB/filename).read_bytes()
        else:return connection.respond(HTTPStatus.NOT_FOUND,'Not found')
        h=Headers({'Content-Type':mime,'Content-Length':str(len(content)),'Cache-Control':'no-store',
                   'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
                   'Permissions-Policy':'microphone=(self), camera=()',
                   'Content-Security-Policy':"default-src 'self'; script-src 'self'; connect-src 'self' ws://"+address+"; style-src 'self' 'unsafe-inline'; media-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"})
        return Response(200,'OK',h,content)
    async def handler(ws):
        loop=asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=1) as workers:
            async def invoke(f,*args):return await loop.run_in_executor(workers,f,*args)
            room=await invoke(Room,db)
            try:
                await ws.send(json.dumps(await invoke(room.state,'ready')))
                while True:
                    try:
                        raw=await asyncio.wait_for(ws.recv(),timeout=900)
                    except asyncio.TimeoutError:
                        await ws.close(1000,'idle')
                        break
                    try:
                        payload=await invoke(room.feed,raw) if isinstance(raw,bytes) else await invoke(room.command,json.loads(raw))
                    except (ValueError,sqlite3.IntegrityError,TypeError,KeyError) as error:
                        payload={'type':'error','message':str(error)[:160]}
                    await ws.send(json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(',',':')))
            except ConnectionClosed:pass
            finally:await invoke(room.close)
    async with serve(handler,'127.0.0.1',port,process_request=http,origins=[site],compression=None,
                     server_header=None,max_queue=4,max_size=65000,close_timeout=2,logger=log):
        print('Lovely Cocktail Party   '+site+'   Ctrl+C to stop',flush=True)
        if open_page:webbrowser.open(site)
        done=asyncio.Event()
        for sig in (signal.SIGINT,signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig,done.set)
        await done.wait()

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--port',type=int,default=8769)
    args.add_argument('--db',type=Path,default=ROOT/'private/profiles.sqlite')
    args.add_argument('--open',action='store_true')
    options=args.parse_args()
    asyncio.run(run(options.port,options.db,options.open))
