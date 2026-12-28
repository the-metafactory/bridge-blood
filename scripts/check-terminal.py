import os,pty,fcntl,termios,struct,time,select,subprocess,json,uuid
from pathlib import Path
from tempfile import TemporaryDirectory

binary = os.environ.get("BRIDGE_BIN", "./bridge_blood")

def walkthrough(cols,rows,mode,state):
    master,slave=pty.openpty()
    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',rows,cols,0,0))
    env={k:v for k,v in os.environ.items() if not k.startswith("BRIDGE_")}
    instance=str(uuid.uuid4())
    env.update(XDG_STATE_HOME=state,BRIDGE_INSTANCE=instance,BRIDGE_DEMO="1" if mode=="demo" else "0")
    if mode=="start":
        env["SOMA_HOME"]=state
        registry=Path(state)/"memory"/"STATE"/"work.json"
        registry.parent.mkdir(parents=True)
        stamp=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())
        registry.write_text(json.dumps({"sessions":{str(i):{
            "sessionUUID":str(i),"substrate":"cli","task":"x"*350,"phase":"complete","updatedAt":stamp
        } for i in range(2000)}}))
    proc=subprocess.Popen([binary,mode],stdin=slave,stdout=slave,stderr=slave,
                          env=env)
    def check(key,fragment):
        if key: os.write(master,key)
        data=b''
        end=time.monotonic()+24
        while time.monotonic()<end and select.select([master],[],[],max(0,end-time.monotonic()))[0]:
            data+=os.read(master,65536)
            if fragment in data and (key==b"q" or data.endswith(b"\x1b[J")): return
        raise AssertionError((mode,cols,key,fragment,len(data),proc.poll()))
    try:
        check(None,b'1 decision' if mode=='demo' else b'of ')
        def query(scope):
            output=subprocess.check_output([binary,"status",scope],env=env,timeout=10)
            result=json.loads(output)
            assert result["ok"] and result["demo"]==(mode=="demo")
            return result
        everything=query("--all")
        brief=query("--brief")
        assert everything["total"]==brief["total"]==len(everything["rows"])
        if mode=="start":
            assert len(everything["rows"])-len(brief["rows"])==2000
            check(b'm',b'm hide')
            check(b'm',b'm show')
        if mode=='demo':
            check(b'\r',b'Rex location')
            check(b'\x1b',b'Publish the field')
            check(b'j',b'Review navigation')
            check(b'd',b'Laptop offline')
            check(b'\r',b'no live target')
            check(b'd',b'Laptop reconnected')
            check(b'b',b'Review navigation')
            check(b'j',b'Inspect cache')
            check(b'\r',b'No live pane')
        check(b's',b'SOURCE COVERAGE')
        check(b'b',b'of ' if mode=='start' else b'Inspect cache')
        check(b'f',b'FILTERS')
        check(b' ',b'Source')
        check(b'\r',b'source=rex')
        check(b'/',b'Search /')
        check(b'qrb',b'qrb')
        check(b'\x15',b'Search /')
        if mode=='demo':
            check(b'glossary',b'Update glossary')
            check(b'\r',b'/glossary')
        else:
            check(b'\r',b'source=rex')
        check(b'x',b'f filter')
        check(b'q',b'\x1b[?1049l')
        assert proc.wait(timeout=3)==0
        assert not Path('/tmp/bridge-blood-'+instance).exists()
        print(mode,cols,rows,'pass')
    finally:
        if proc.poll() is None: proc.terminate()
        os.close(slave)
        os.close(master)


for cols,rows,mode in [(128,32,'demo'),(47,20,'demo'),(115,26,'start')]:
    with TemporaryDirectory() as state:
        walkthrough(cols,rows,mode,state)
