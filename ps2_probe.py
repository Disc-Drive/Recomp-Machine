"""Compile and run a host regression test against the managed runtime headers."""
import hashlib
from pathlib import Path
import ps2_overlay

PRELUDE=r'''
#include "ps2_runtime_macros.h"
#include <atomic>
#include <iostream>
#include <stdexcept>
#include <unordered_map>
struct ProbeRuntime {
    std::unordered_map<uint32_t,uint64_t> words;
    ProbeRuntime& memory(){ return *this; }
    bool hasFunction(uint32_t pc){return pc==0x1008ac;}
    void handleSyscall(uint8_t*,R5900Context*,uint32_t){throw std::runtime_error("Unexpected syscall");}
    #define PROBE_ACCESS(n,t) t read##n(uint32_t address){return words[address];} \
        void write##n(uint32_t address,t value){words[address]=value;}
    PROBE_ACCESS(8,uint8_t)
    PROBE_ACCESS(16,uint16_t)
    PROBE_ACCESS(32,uint32_t)
    PROBE_ACCESS(64,uint64_t)
    __m128i read128(uint32_t){return _mm_setzero_si128();}
    void write128(uint32_t,__m128i){}
};
'''

TEST=r'''
int main(){
    ProbeRuntime rt;
    R5900Context storage;
    auto *ctx=&storage;
    SET_GPR_U64(ctx,31,0x1008ac);
    SET_GPR_U64(ctx,28,0x15b4f0);
    ctx->pc=0x570380;
    rt.words={{0x570380,0x3c030014},{0x570384,0x2463aab0},
              {0x570388,0x03e00008},{0x57038c,0xaf83ae60}};
    recomp_overlay::run(nullptr,ctx,&rt);
    if(ctx->pc!=0x1008ac || rt.read32(0x156350)!=0x13aab0)return 1;
    const uint32_t pc=0x1a28e8;
    rt.words[pc]=0x44822800;
    SET_GPR_U64(ctx,2,0x3fc00000);
    if(!recomp_overlay::repair(nullptr,ctx,&rt,pc,0x44822800) ||
       ctx->pc!=pc+4 || ctx->f[5]!=1.5f)return 2;
    if(recomp_overlay::repair(nullptr,ctx,&rt,pc,0x44822801))return 3;
    rt.words[pc]=0x03e00008;
    if(recomp_overlay::repair(nullptr,ctx,&rt,pc,0x03e00008))return 4;
    ctx->r[1]=_mm_set_epi32(1,2,3,4);
    ctx->r[2]=_mm_set_epi32(2,3,4,5);
    constexpr uint32_t paddw=(28u<<26)|(1u<<21)|(2u<<16)|(3u<<11)|8u;
    rt.words[pc]=paddw;
    if(!recomp_overlay::repair(nullptr,ctx,&rt,pc,paddw))return 5;
    if(_mm_extract_epi32(ctx->r[3],0)!=9 || _mm_extract_epi32(ctx->r[3],3)!=3)return 6;
    return 0;
}
'''


def source(vector_code):
    bridge=ps2_overlay.BRIDGE.replace("@RANGES@","pc>=0x100000 && pc<0x6ecb80")
    return PRELUDE+bridge.replace("// VECTOR_CASES",vector_code).replace("PS2Runtime","ProbeRuntime")+TEST


def verify(root,vector_code,run,history):
    code=source(vector_code)
    key=hashlib.sha256(code.encode()).hexdigest()
    folder=Path(root)/"probe"
    folder.mkdir(exist_ok=True)
    cpp=folder/"check.cpp"
    exe=folder/"check.exe"
    cpp.write_text(code,encoding="utf-8")
    rc=run("Compiling PS2 runtime tests",["clang++","-std=c++20","-msse4.1",
        "-I"+str(root/"ps2xRuntime/include"),"-I"+str(root/"ps2xIOP/include"),
        str(cpp),"-o",str(exe)],folder,timeout=180)
    if not rc:
        rc=run("Testing PS2 instruction fallback",[str(exe)],folder,timeout=30)
    history.record("runtime test",key[:12],{}, "passed" if rc==0 else "failed")
    return rc
