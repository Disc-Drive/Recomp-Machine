import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
import ps2_overlay as overlay


class OverlayTests(unittest.TestCase):
    def test_program_ranges_include_zero_fill(self):
        with tempfile.TemporaryDirectory() as folder:
            elf=Path(folder)/"boot"
            header=bytearray(52)
            struct.pack_into("<I",header,28,52)
            struct.pack_into("<HH",header,42,32,4)
            segments=[(1,0x100000,0x56300,0x67c80),(1,0x167c80,0,0x4c3680),
                      (1,0x62b300,0,0xc1880),(4,0x800000,0,0x10000)]
            elf.write_bytes(header+b"".join(struct.pack("<8I",kind,0,base,0,size,length,5,16)
                                             for kind,base,size,length in segments))
            self.assertEqual(overlay.load_ranges(elf),[(0x100000,0x6ecb80)])

    def test_patch_checks_pinned_layout(self):
        with self.assertRaises(ValueError):
            overlay.patch("other scheduler",[(0x100000,0x200000)])
        self.assertEqual(overlay.patch("original",[]),"original")

    @unittest.skipUnless(shutil.which("g++"),"Requires a C++ compiler")
    def test_dynamic_code(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"overlay.cpp"
            path.write_text(STUB+overlay.BRIDGE.replace("@RANGES@","pc >= 0x100000 && pc <= 0x6ecb7c")+PROBE)
            exe=path.with_suffix(".exe")
            subprocess.run(["g++","-std=c++20",str(path),"-o",str(exe)],check=True)
            result=subprocess.run([str(exe)],cwd=folder,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn("pc=0x00570280",(Path(folder)/".recomp-trap.txt").read_text())


STUB=r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <unordered_map>
struct R5900Context {
    uint32_t pc=0,branch_pc=0;
    uint64_t r[32]={}, hi=0,lo=0;
    bool in_delay_slot=false;
    float f[32]={}, f_acc=0;
    uint32_t fcr31=0;
};
#define GPR_U64(c,i) ((i)?(c)->r[i]:0)
#define SET_GPR_U64(c,i,v) do{if(i)(c)->r[i]=(v);}while(0)
#define SET_GPR_S32(c,i,v) SET_GPR_U64(c,i,int32_t(v))
#define GPR_VEC GPR_U64
#define SET_GPR_VEC SET_GPR_U64
#define FPU_CVT_S_W(a) float(a)
#define FPU_ADD_S(a,b) ((a)+(b))
#define FPU_SUB_S(a,b) ((a)-(b))
#define FPU_MUL_S(a,b) ((a)*(b))
#define FPU_DIV_S(a,b) ((a)/(b))
#define FPU_SQRT_S(a) std::sqrt(a)
#define FPU_RSQRT_S(a,b) ((a)/std::sqrt(b))
struct PS2Runtime {
    std::unordered_map<uint32_t,uint64_t> data;
    PS2Runtime& memory(){ return *this; }
    bool hasFunction(uint32_t pc){ return pc==0x1008ac || pc==0x570290; }
    void handleSyscall(uint8_t*,R5900Context*,uint32_t){assert(false);}
    #define ACCESS(n,t) t read##n(uint32_t addr){return data[addr];} \
        void write##n(uint32_t addr,t value){data[addr]=value;}
    ACCESS(8,uint8_t)
    ACCESS(16,uint16_t)
    ACCESS(32,uint32_t)
    ACCESS(64,uint64_t)
    ACCESS(128,uint64_t)
};
'''

PROBE=r'''
int main() {
    using namespace recomp_overlay;
    PS2Runtime rt;
    R5900Context c;
    assert(!eligible(0) && !eligible(0x570281) && !eligible(0x700000));
    c.pc=0x570280;
    c.r[29]=0x1fdfce0;
    c.r[31]=0x1008ac;
    c.r[28]=0x15b4f0;
    // The reported prologue ends after four known words. Use a simulated
    // native dispatch point there, without assuming what follows it.
    rt.data={{0x570280,0x27bdfff0},{0x570284,0x3c030014},
             {0x570288,0xffbf0000},{0x57028c,0x2463a8b0}};
    run(nullptr,&c,&rt);
    assert(c.pc==0x570290 && c.r[29]==0x1fdfcd0 && c.r[3]==0x13a8b0);
    assert(rt.read64(0x1fdfcd0)==0x1008ac);
    // Separate function shown in the report's record preview.
    c.pc=0x570380;
    rt.data={{0x570380,0x3c030014},{0x570384,0x2463aab0},
             {0x570388,0x03e00008},{0x57038c,0xaf83ae60}};
    run(nullptr,&c,&rt);
    assert(c.pc==0x1008ac && !c.in_delay_slot && rt.read32(0x156350)==0x13aab0);
    // A branch at the slice boundary still executes its delay slot.
    c.pc=0x570400;
    rt.data={{0x57047c,0x03e00008},{0x570480,0x24020007}};
    run(nullptr,&c,&rt);
    assert(c.pc==0x1008ac && c.r[2]==7);
    c.pc=0x570280;
    rt.data={{0x570280,0x08000000|(0x570280>>2)},{0x570284,0x24420001}};
    run(nullptr,&c,&rt);
    assert(c.pc==0x570280 && c.r[2]==23);
    // Exact reported MTC1 v0,f5, followed by a synthetic MFC1 round trip.
    for(uint32_t value:{0u,0x80000000u,0x3fc00000u,0xffa01234u,0xffffffffu}) {
        c.pc=0x1a28e8;
        SET_GPR_U64((&c),2,0x1234567800000000ull|value);
        rt.data={{c.pc,0x44822800},{c.pc+4,0x44032800},{c.pc+8,0x03e00008}};
        run(nullptr,&c,&rt);
        uint32_t f5;
        std::memcpy(&f5,&c.f[5],4);
        assert(c.pc==0x1008ac && f5==value);
        assert(GPR_U64((&c),3)==uint64_t(int32_t(value)));
    }
    auto single=[](unsigned fn,unsigned fd,unsigned fs,unsigned ft) {
        return 0x46000000u|(ft<<16)|(fs<<11)|(fd<<6)|fn;
    };
    auto sequence=[&](std::initializer_list<uint32_t> words) {
        c.pc=0x1a28e8;
        rt.data.clear();
        unsigned pos=c.pc;
        for(auto w:words){rt.data[pos]=w;pos+=4;}
        rt.data[pos]=0x03e00008;
        run(nullptr,&c,&rt);
        assert(c.pc==0x1008ac);
    };
    c.f[1]=2; c.f[2]=3;
    sequence({single(0,3,1,2),single(0x1a,0,3,1),single(0x1d,4,1,2),
              single(4,6,0,4),single(3,7,4,1)});
    assert(c.f[3]==5 && c.f_acc==10 && c.f[4]==4 && c.f[6]==2 && c.f[7]==2);
    c.f[1]=-2.75f;
    sequence({single(0x24,2,1,0),0x468010e0,0x44041000});
    assert(c.f[3]==-2 && GPR_U64((&c),4)==uint64_t(-2));
    c.f[1]=1; c.f[2]=3;
    sequence({single(0x34,0,1,2),0x45010002,0x24020007,0x24020009,0x4443f800});
    assert(GPR_U64((&c),2)==7 && (GPR_U64((&c),3)&0x800000u));
    sequence({0x45020001,0x2402000b});
    assert(GPR_U64((&c),2)==7);
    sequence({0x44c0f800,0x4443f800});
    assert(GPR_U64((&c),3)==0);
    c.pc=0x570280;
    rt.data[0x570280]=0x48000000;
    try { run(nullptr,&c,&rt); } catch(const std::runtime_error&) {return 0;}
    return 1;
}
'''
