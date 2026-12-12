"""Local feedback loop. Runtime transports exchange numbers only."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import time
import managed_process

BATCHES=(8,16,32,64)


class Desktop:
    def __init__(self, folder):
        self.folder=Path(folder)

    def read(self,name):
        try:
            with (self.folder/name).open("rb") as f:
                return f.read(512).decode("ascii","replace")
        except OSError:
            return ""

    def send(self,session,seq,batch):
        tmp=self.folder/".rm-pending"
        tmp.write_text(f"{session} {seq} {batch}\n",encoding="ascii")
        os.replace(tmp,self.folder/".rm-control")


class Device:
    def __init__(self,sdk,package):
        if not re.fullmatch(r"com\.recompmachine\.ps2\.g[0-9a-f]{16}",package):
            raise ValueError("Select a PS2 Android build")
        self.program=Path(sdk)/"platform-tools"/"adb.exe"
        self.package=package
        if not self.program.is_file():
            raise ValueError("Install Android platform tools in Settings")
        self.call("pwd")

    def call(self,*args,data=None):
        result=managed_process.run([str(self.program),"-d","shell","-T","run-as",self.package,*args],
            input=data,capture_output=True,timeout=6,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
        if result.returncode:
            raise RuntimeError("Cannot connect to the installed debug APK over USB")
        return result.stdout[:512].decode("ascii","replace")

    def read(self,name):
        if name not in (".rm-sample",".rm-fault"):raise ValueError("Unknown sample")
        try:
            return self.call("head","-c","512","files/"+name)
        except RuntimeError:
            self.call("pwd")
            return ""

    def send(self,session,seq,batch):
        self.call("tee","files/.rm-control",data=f"{session} {seq} {batch}\n".encode("ascii"))


@dataclass(frozen=True)
class Sample:
    session:int
    seq:int
    batch:int
    pc:int
    steps:int
    ticks:int
    ms:int

    @staticmethod
    def parse(line):
        if not re.fullmatch(r"[0-9]{1,20}( [0-9]{1,20}){6}\s*",line):return None
        s=Sample(*map(int,line.split()))
        return s if s.batch in BATCHES and s.ms>=1000 and s.seq>0 else None


def metrics(samples):
    return {"steps":int(statistics.median(s.steps*1000/s.ms for s in samples)),
            "ticks":round(statistics.median(s.ticks*1000/s.ms for s in samples),2),
            "distinct_pcs":len({s.pc for s in samples})}


def improved(before,after):
    # Reject a faster spin loop and regressions in guest timing.
    return (after["distinct_pcs"]>1 and after["ticks"]>0 and
            after["ticks"]>=before["ticks"]*.95 and
            after["steps"]>=before["steps"]*1.05 and after["steps"]>0)


class Tuner:
    def __init__(self,ai,history,notify):
        self.ai,self.history,self.notify=ai,history,notify
        self.session=None
        self.last=0
        self.samples=[]
        self.trial=None
        self.active=32
        self.done=False
        self.rounds=0
        self.cooldown=0
        self.baseline=None

    def propose(self,before):
        prior=self.history.prior("slice","overlay")
        if type(prior) is int and prior in BATCHES and not self.rounds:
            return prior
        if not self.ai:return 32
        client,model,limit=self.ai
        prompt=("Choose one PS2 interpreter instruction batch for a short measured trial. "
                "Current 32. 8 and 16 yield more often. 64 reduces dispatch overhead. "
                "Choose 32 to hold. Return only a JSON object with integer key batch. "
                "Measurements are guest instructions per second, vertical sync ticks per second "
                "and distinct program counters. Avoid optimizing idle loops. "+json.dumps(before))
        try:
            text,end=client.chat(model,prompt,min(limit,128))
            choice=json.loads(text)["batch"]
            if end in ("stop","unknown") and type(choice) is int and choice in BATCHES:
                return choice
        except Exception:
            pass
        self.notify("No usable local model response. Keeping default timing.")
        return 32

    def update(self,s):
        if s.session!=self.session:
            self.__init__(self.ai,self.history,self.notify)
            self.session=s.session
            self.notify("Receiving live PS2 measurements")
        if s.seq<=self.last:return None
        self.last=s.seq
        if s.batch!=self.active:return self.active
        if s.ms>2500:
            self.samples.clear()
            return self.active
        self.samples.append(s)
        if len(self.samples)<5:return self.active
        result=metrics(self.samples)
        self.samples.clear()
        if self.done:
            # Check the accepted trial again as scenes change. Never keep a
            # setting that stalls guest time. Bound inference per session.
            if self.active!=32 and self.baseline and (result["ticks"]==0 or
                    result["ticks"] < self.baseline["ticks"]*.85):
                self.history.record("slice","overlay",self.active,"reverted")
                self.active=32
                self.notify("Guest timing regressed. Restored default timing.")
            self.cooldown+=1
            if self.active==32 and self.rounds<3 and self.cooldown>=6:
                self.done=False
                self.cooldown=0
                self.trial=None
            return self.active
        if self.trial is None:
            if result["distinct_pcs"]<2 or result["steps"]==0:
                self.notify("Waiting for guest progress")
                return 32
            self.active=self.propose(result)
            self.rounds+=1
            if self.active==32:
                self.done=True
                self.notify("Keeping the default PS2 timing")
            else:
                self.trial=result
                self.notify(f"Testing {self.active} instructions per dispatch")
        else:
            ok=improved(self.trial,result)
            self.history.record("trial",str(self.active),[self.trial,result],"passed" if ok else "reverted")
            self.history.record("slice","overlay",self.active,"passed" if ok else "reverted")
            self.done=True
            self.baseline=self.trial
            if ok:self.notify(f"Keeping {self.active} instructions per dispatch for this session")
            else:
                self.active=32
                self.notify("Restored default timing after the trial")
        return self.active


def monitor(channel,ai,history,cancel,notify):
    tuner=Tuner(ai,history,notify)
    last_fault=""
    idle=time.monotonic()
    notify("Waiting for PS2 interpreter activity")
    while not cancel.is_set():
        try:
            fault=channel.read(".rm-fault").strip()
            if not fault:last_fault=""
            if fault and fault!=last_fault and re.fullmatch(r"[0-9a-fA-F]{8} [0-9a-fA-F]{8}",fault):
                last_fault=fault
                pc,word=fault.split()
                history.record("runtime",word,pc,"stopped")
                notify("PS2 stopped at "+pc+" on "+word)
                if ai:
                    client,model,limit=ai
                    try:
                        advice,_=client.chat(model,"Decode the R5900 word 0x"+word+" at 0x"+pc+
                            ". Recommend an existing PS2Recomp helper and a precise regression test. No commands.",min(limit,512))
                        history.record("diagnosis",word,advice[:3000],"proposal")
                        notify("Local model review: "+advice[:800])
                    except Exception:
                        notify("Local model review unavailable")
            sample=Sample.parse(channel.read(".rm-sample"))
            if sample:
                choice=tuner.update(sample)
                if choice is not None and not cancel.is_set():
                    channel.send(sample.session,sample.seq,choice)
                    idle=time.monotonic()
        except (OSError,RuntimeError,subprocess.TimeoutExpired):
            if time.monotonic()-idle>20:
                notify("Live connection unavailable. Start the updated game and reconnect.")
                return
        cancel.wait(.8)
