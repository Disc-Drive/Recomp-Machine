import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import compatibility
import live_repair as live
import ps2_review
import ps2_mmi
import ps2_overlay
import ps2_live


class LiveTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.db=self.history("one")
        self.client=Mock()
        self.client.chat.return_value=('{"batch":64}',"stop")
        self.ai=(self.client,"example",512)
        self.tuner=live.Tuner(self.ai,self.db,Mock())

    def history(self,game,revision="r1",target="Android"):
        return compatibility.History("PS2",revision,target,game,self.path)

    def samples(self,first,batch,speed,ticks=60):
        for i in range(first,first+5):
            value=self.tuner.update(live.Sample(1,i,batch,0x100000+4*i,speed,ticks,1000))
        return value

    def test_live_trial_and_rollback(self):
        self.assertEqual(self.samples(1,32,1000),64)
        self.assertEqual(self.samples(6,64,1200),64)
        self.assertEqual(self.db.prior("slice","overlay"),64)
        self.assertIsNone(self.history("two").prior("slice","overlay"))
        self.assertEqual(self.samples(11,64,1500,0),32)
        self.assertIsNone(self.db.prior("slice","overlay"))
        self.assertIn("reverted",self.db.recent()[0])

    def test_stalled_and_slow_trials(self):
        self.samples(1,32,1000)
        self.assertEqual(self.samples(6,64,700),32)
        self.assertIsNone(self.db.prior("slice","overlay"))
        self.assertIsNone(self.tuner.update(live.Sample(1,1,32,4,0,0,1000)))
        self.assertEqual(self.tuner.update(live.Sample(2,1,32,4,0,0,1000)),32)

    def test_refuse_injected_batch(self):
        self.client.chat.return_value=('{"batch":"64; run command"}',"stop")
        self.assertEqual(self.samples(1,32,100),32)
        self.assertIsNone(live.Sample.parse("bad"))
        self.assertIsNone(live.Sample.parse("1 0 85 1 3 4 1000"))
        self.assertEqual(live.Sample.parse("1 5 32 2 10 5 1000\n").steps,10)

    def test_database_reuse_scope(self):
        self.db.record("header","memcpy","cstring","passed")
        self.assertEqual(self.history("two").prior("header","memcpy",shared=True),"cstring")
        self.assertIsNone(self.history("two","r2").prior("header","memcpy",shared=True))
        self.assertIsNone(self.history("two",target="Windows").prior("header","memcpy",shared=True))

    def test_multistep_build_and_cached_repair(self):
        log=self.path/"log"
        cpp=self.path/"unit.cpp"
        def build():
            for symbol,header in [("memcpy","cstring"),("array","array")]:
                if "#include <"+header+">" not in cpp.read_text():
                    with log.open("a") as f:
                        f.write(f"recomp-generated/unit.cpp:1:2: error: no member named '{symbol}'\n")
                    return 1,[]
            return 0,["ok"]
        self.client.chat.side_effect=[("cstring","stop"),("array","stop")]
        for db,ai in ((self.db,self.ai),(self.history("two"),None)):
            cpp.write_text("source")
            self.assertEqual(ps2_review.compile_with_retry(build,self.path,log,ai,
                threading.Event(),Mock(),db),(0,["ok"]))
            self.assertIn("#include <array>",cpp.read_text())
        self.assertEqual(self.client.chat.call_count,2)

    def test_memory_retry_and_reuse(self):
        self.client.chat.return_value=("1","stop")
        for db,ai in ((self.db,self.ai),(self.history("two"),None)):
            workers={}
            log=self.path/"memory.log"
            def build():
                if workers.get("jobs")==1:return 0,["ok"]
                with log.open("a") as stream:stream.write("fatal error: out of memory\n")
                return 1,[]
            self.assertEqual(ps2_review.compile_with_retry(build,self.path,log,ai,
                threading.Event(),Mock(),db,workers),(0,["ok"]))
        self.assertEqual(self.client.chat.call_count,1)

    def test_fault_saved_and_reviewed(self):
        stop=threading.Event()
        channel=live.Desktop(self.path)
        (self.path/".rm-fault").write_text("001a28e8 44822800\n")
        self.client.chat.return_value=("MTC1 test","stop")
        def notify(msg):
            if msg.startswith("Local model review"):stop.set()
        with patch.object(stop,"wait",side_effect=lambda _:stop.set()):
            live.monitor(channel,self.ai,self.db,stop,notify)
        self.assertIn("44822800",self.client.chat.call_args.args[1])
        self.assertIn("MTC1 test",json.loads(self.db.recent()[0][-1]))

    def test_device_fixed_command(self):
        program=self.path/"platform-tools"/"adb.exe"
        program.parent.mkdir()
        program.touch()
        with patch.object(live.managed_process,"run",return_value=Mock(returncode=0,stdout=b"")) as run:
            with self.assertRaises(ValueError):live.Device(self.path,"invalid package")
            device=live.Device(self.path,"com.recompmachine.ps2.g0123456789abcdef")
            device.send(1,2,32)
            self.assertEqual(run.call_args.kwargs["input"],b"1 2 32\n")
            self.assertEqual(run.call_args.args[0][-1],"files/.rm-control")
            with self.assertRaises(ValueError):device.read("outside")

    def test_translator_layout_and_hybrid(self):
        with self.assertRaises(ValueError):ps2_mmi.generate("","")
        source='#include <stdexcept>\n        if (!m_runtime.hasFunction(context.pc))\nPS2Runtime::RecompiledFunction function = m_runtime.lookupFunction(context.pc);\nif (checkpointDue(kGuestDispatchCycles))'
        patched=ps2_overlay.patch(source,[(0x100000,0x200000)],"case 28: break;",ps2_live.HELPERS)
        self.assertIn("liveSlice(ctx->pc,runtime)",patched)
        self.assertIn("++instructions;",patched)
        self.assertIn("case 28: break;",patched)
        path=self.path/"test.cpp"
        path.write_text('throw std::runtime_error("Unhandled opcode: 0x11 at 0x1A28E8 raw=0x44822800");')
        ps2_review.review(self.path,self.path,"b"*64,None,threading.Event(),Mock(),hybrid=True)
        self.assertIn("recomp_overlay::repair(rdram,ctx,runtime,0x1A28E8u,0x44822800u)",path.read_text())
