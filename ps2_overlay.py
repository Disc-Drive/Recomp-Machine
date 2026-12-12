"""Use the upstream EE scheduler and memory bus for code populated after ELF load."""
import struct
from pathlib import Path

SCHEDULER = "ps2xRuntime/src/lib/Kernel/EeScheduler.cpp"


def load_ranges(elf):
    # Include the zero-filled portion of PT_LOAD. Games can populate it later.
    with Path(elf).open("rb") as stream:
        header = stream.read(52)
        offset = struct.unpack_from("<I", header, 28)[0]
        stride, count = struct.unpack_from("<HH", header, 42)
        if stride < 32 or count > 4096:
            return []
        ranges = []
        for index in range(count):
            stream.seek(offset + stride * index)
            entry = stream.read(32)
            if len(entry) != 32:
                raise ValueError("Incomplete PS2 program header")
            kind, _, base, _, _, length, _, _ = struct.unpack("<8I", entry)
            if kind == 1 and length >= 4 and base + length <= 0x02000000:
                ranges.append((base, base + length))
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def patch(source, ranges, vector_code="", live_code=""):
    if not ranges:
        if vector_code: raise ValueError("PS2 ELF contains no usable memory ranges")
        return source
    allowed = " || ".join(f"(pc >= 0x{lo:x}u && pc <= 0x{hi-4:x}u)" for lo, hi in ranges)
    bridge=BRIDGE.replace("@RANGES@",allowed).replace("// VECTOR_CASES",vector_code)
    if live_code:
        bridge=bridge.replace("// LIVE_HELPERS",live_code).replace("/*SLICE*/32","liveSlice(ctx->pc,runtime)")
        bridge=bridge.replace("// COUNT_STEP","++instructions;")
    edits = [
        ('#include <stdexcept>', '#include <stdexcept>\n' + bridge),
        ('        if (!m_runtime.hasFunction(context.pc))', '''        const bool nativeEntry = m_runtime.hasFunction(context.pc);
        const bool overlayEntry = !nativeEntry && recomp_overlay::eligible(context.pc) &&
            m_runtime.missingFunctionPolicy() == PS2Runtime::MissingFunctionPolicy::ContinueToTarget;
        if (!nativeEntry && !overlayEntry)'''),
        ('PS2Runtime::RecompiledFunction function = m_runtime.lookupFunction(context.pc);',
         'PS2Runtime::RecompiledFunction function = overlayEntry ? recomp_overlay::run : m_runtime.lookupFunction(context.pc);'),
    ]
    if live_code:
        edits.append(("if (checkpointDue(kGuestDispatchCycles))",
            "if (checkpointDue(overlayEntry ? kGuestDispatchCycles * recomp_overlay::batch / 32u : kGuestDispatchCycles))"))
    for anchor, replacement in edits:
        if source.count(anchor) != 1:
            raise ValueError("Pinned PS2 scheduler layout changed")
        source = source.replace(anchor, replacement, 1)
    return source


BRIDGE = r'''
#include <cmath>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <string>

namespace recomp_overlay {
inline bool eligible(uint32_t pc) {
    return pc != 0 && (pc & 3u) == 0 && (@RANGES@);
}

[[noreturn]] static void unsupported(uint32_t pc, uint32_t word) {
    char message[128];
    std::snprintf(message,sizeof(message),"[PS2 overlay] unsupported pc=0x%08x raw=0x%08x",pc,word);
    std::cerr << message << std::endl;
    const char *dir=std::getenv("RECOMP_GAME_ROOT");
    auto path=std::string(dir ? dir : ".")+"/.recomp-trap.txt";
    if(auto *file=std::fopen(path.c_str(),"w")) {
        std::fprintf(file,"%s\n",message);
        std::fclose(file);
    }
    if(const char *live=std::getenv("RECOMP_LIVE_DIR")) {
        const auto fault=std::string(live)+"/.rm-fault";
        if(auto *file=std::fopen(fault.c_str(),"w")) {
            std::fprintf(file,"%08x %08x\n",pc,word);
            std::fclose(file);
        }
    }
    throw std::runtime_error(message);
}

// Execute a bounded slice. Keep each branch and its delay slot together.
// The scheduler retains ownership of interrupts, scheduling and native dispatch.
// LIVE_HELPERS
static void slice(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime, unsigned budget) {
    auto &mem=runtime->memory();
    static thread_local unsigned entries=0;
    if(budget>1 && entries++ < 4) std::fprintf(stderr,"[PS2 overlay] executing pc=0x%08x\n",ctx->pc);
    bool delay=false;
    uint32_t destination=0;
    for(unsigned steps=0; steps<budget || delay; ++steps) {
        const uint32_t pc=ctx->pc;
        if(!eligible(pc)) {
            if(delay) unsupported(pc,0);
            return;
        }
        if(!delay && steps && runtime->hasFunction(pc)) return;
        // COUNT_STEP
        const uint32_t word=mem.read32(pc);
        const unsigned op=word>>26, rs=(word>>21)&31, rt=(word>>16)&31;
        const unsigned rd=(word>>11)&31, sa=(word>>6)&31, fn=word&63;
        const uint64_t a=GPR_U64(ctx,rs), b=GPR_U64(ctx,rt);
        const uint32_t x=uint32_t(a), y=uint32_t(b), imm=word&65535u;
        const int32_t simm=int16_t(imm);
        const uint32_t addr=x+uint32_t(simm);
        const uint32_t target=pc+4+uint32_t(simm)*4;
        uint32_t next=delay ? destination : pc+4;
        ctx->in_delay_slot=delay;
        bool branch=false;
        auto put=[&](unsigned r,uint64_t v) { SET_GPR_U64(ctx,r,v); };
        auto put32=[&](unsigned r,uint32_t v) { SET_GPR_S32(ctx,r,v); };
        auto jump=[&](uint32_t to) {
            if(delay || (to&3)) unsupported(pc,word);
            ctx->branch_pc=pc;
            destination=to;
            branch=true;
        };
        auto conditional=[&](bool take,bool likely) {
            if(delay) unsupported(pc,word);
            if(!take && likely) next=pc+8;
            else jump(take ? target : pc+8);
        };
        switch(op) {
        case 0:
            switch(fn) {
            case 0: put32(rd,y<<sa); break;
            case 2: put32(rd,y>>sa); break;
            case 3: put32(rd,int32_t(y)>>sa); break;
            case 4: put32(rd,y<<(x&31)); break;
            case 6: put32(rd,y>>(x&31)); break;
            case 7: put32(rd,int32_t(y)>>(x&31)); break;
            case 8: jump(x); break;
            case 9: jump(x); put(rd,pc+8); break;
            case 10: if(!b) put(rd,a); break;
            case 11: if(b) put(rd,a); break;
            case 12:
                if(delay) unsupported(pc,word);
                ctx->pc=pc+4;
                runtime->handleSyscall(rdram,ctx,(word>>6)&0xfffff);
                return;
            case 15: std::atomic_thread_fence(std::memory_order_seq_cst); break;
            case 16: put(rd,ctx->hi); break;
            case 17: ctx->hi=a; break;
            case 18: put(rd,ctx->lo); break;
            case 19: ctx->lo=a; break;
            case 20: put(rd,b<<(x&63)); break;
            case 22: put(rd,b>>(x&63)); break;
            case 23: put(rd,int64_t(b)>>(x&63)); break;
            case 24: case 25: {
                uint64_t product=fn==24 ? uint64_t(int64_t(int32_t(x))*int32_t(y)) : uint64_t(x)*y;
                ctx->lo=int32_t(product);
                ctx->hi=int32_t(product>>32);
                put(rd,ctx->lo);
                break;
            }
            case 26: case 27: {
                int64_t lhs=fn==26 ? int64_t(int32_t(x)) : int64_t(x);
                int64_t rhs=fn==26 ? int64_t(int32_t(y)) : int64_t(y);
                ctx->lo=int32_t(rhs ? lhs/rhs : (lhs<0 ? 1 : -1));
                ctx->hi=int32_t(rhs ? lhs%rhs : lhs);
                break;
            }
            case 33: put32(rd,x+y); break;
            case 35: put32(rd,x-y); break;
            case 36: put(rd,a&b); break;
            case 37: put(rd,a|b); break;
            case 38: put(rd,a^b); break;
            case 39: put(rd,~(a|b)); break;
            case 42: put(rd,int64_t(a)<int64_t(b)); break;
            case 43: put(rd,a<b); break;
            case 45: put(rd,a+b); break;
            case 47: put(rd,a-b); break;
            case 56: case 60: put(rd,b<<(sa+(fn==60?32:0))); break;
            case 58: case 62: put(rd,b>>(sa+(fn==62?32:0))); break;
            case 59: case 63: put(rd,int64_t(b)>>(sa+(fn==63?32:0))); break;
            default: unsupported(pc,word);
            }
            break;
        case 1:
            if(rt&12) unsupported(pc,word);
            conditional((int64_t(a)>=0)==bool(rt&1),rt&2);
            if(rt&16) put(31,pc+8);
            break;
        case 2: case 3:
            jump(((pc+4)&0xf0000000u)|((word&0x03ffffffu)<<2));
            if(op==3) put(31,pc+8);
            break;
        case 4: case 20: conditional(a==b,op==20); break;
        case 5: case 21: conditional(a!=b,op==21); break;
        case 6: case 22: conditional(int64_t(a)<=0,op==22); break;
        case 7: case 23: conditional(int64_t(a)>0,op==23); break;
        case 9: put32(rt,addr); break;
        case 10: put(rt,int64_t(a)<simm); break;
        case 11: put(rt,a<uint64_t(simm)); break;
        case 12: put(rt,a&imm); break;
        case 13: put(rt,a|imm); break;
        case 14: put(rt,a^imm); break;
        case 15: put32(rt,imm<<16); break;
        case 17: { // COP1: fs, ft and fd share the rd, rt and sa fields.
            const unsigned fs=rd, ft=rt, fd=sa;
            constexpr uint32_t condition=0x00800000u;
            auto bits=[&](unsigned index) {
                uint32_t value;
                std::memcpy(&value,&ctx->f[index],4);
                return value;
            };
            auto store=[&](unsigned index,uint32_t value) {
                std::memcpy(&ctx->f[index],&value,4);
            };
            switch(rs) {
            case 0: put32(rt,bits(fs)); break; // MFC1
            case 2: put32(rt,fs==31 ? ctx->fcr31 : 0u); break;
            case 4: store(fs,y); break; // MTC1 transfers bits, including NaN payloads.
            case 6: if(fs==31) ctx->fcr31=y&0x0183ffffu; break;
            case 8:
                if(rt>3) unsupported(pc,word);
                conditional(bool(ctx->fcr31&condition)==bool(rt&1),bool(rt&2));
                break;
            case 20:
                if(fn!=0x20) unsupported(pc,word);
                ctx->f[fd]=FPU_CVT_S_W(int32_t(bits(fs)));
                break;
            case 16: {
                const float left=ctx->f[fs], right=ctx->f[ft];
                float &out=ctx->f[fd];
                switch(fn) {
                case 0: out=FPU_ADD_S(left,right); break;
                case 1: out=FPU_SUB_S(left,right); break;
                case 2: out=FPU_MUL_S(left,right); break;
                case 3:
                    if(right==0.0f) ctx->fcr31|=0x100000u;
                    out=FPU_DIV_S(left,right);
                    break;
                case 4: out=FPU_SQRT_S(right); break;
                case 5: store(fd,bits(fs)&0x7fffffffu); break;
                case 6: store(fd,bits(fs)); break;
                case 7: store(fd,bits(fs)^0x80000000u); break;
                case 0x16: out=FPU_RSQRT_S(left,right); break;
                case 0x18: ctx->f_acc=FPU_ADD_S(left,right); break;
                case 0x19: ctx->f_acc=FPU_SUB_S(left,right); break;
                case 0x1a: ctx->f_acc=FPU_MUL_S(left,right); break;
                case 0x1c: case 0x1d: case 0x1e: case 0x1f: {
                    const float product=FPU_MUL_S(left,right);
                    const float value=(fn&1) ? FPU_SUB_S(ctx->f_acc,product)
                                             : FPU_ADD_S(ctx->f_acc,product);
                    if(fn&2) ctx->f_acc=value;
                    else out=value;
                    break;
                }
                case 0x0c: case 0x0d: case 0x0e: case 0x0f: case 0x24: {
                    // Avoid out-of-range host float-to-integer conversions.
                    if((bits(fs)&0x7fffffffu)>=0x4f000000u) {
                        store(fd,(bits(fs)>>31) ? 0x80000000u : 0x7fffffffu);
                    } else {
                        float value=left;
                        if(fn==0x0c) value=std::nearbyint(left);
                        if(fn==0x0e) value=std::ceil(left);
                        if(fn==0x0f) value=std::floor(left);
                        store(fd,uint32_t(int32_t(value)));
                    }
                    break;
                }
                case 0x28: out=left<right ? right : left; break;
                case 0x29: out=right<left ? right : left; break;
                default: {
                    if(fn<0x30) unsupported(pc,word);
                    const bool unordered=(bits(fs)&0x7fffffffu)>0x7f800000u ||
                                         (bits(ft)&0x7fffffffu)>0x7f800000u;
                    const bool yes=unordered ? bool(fn&1) :
                        ((fn&2) && left==right) || ((fn&4) && left<right);
                    if(yes) ctx->fcr31|=condition;
                    else ctx->fcr31&=~condition;
                    break;
                }
                }
                break;
            }
            default: unsupported(pc,word);
            }
            break;
        }
        case 25: put(rt,a+uint64_t(simm)); break;
        // VECTOR_CASES
        case 30: { auto v=mem.read128(addr&~15u); SET_GPR_VEC(ctx,rt,v); break; }
        case 31: mem.write128(addr&~15u,GPR_VEC(ctx,rt)); break;
        case 32: put(rt,int8_t(mem.read8(addr))); break;
        case 33: put(rt,int16_t(mem.read16(addr))); break;
        case 35: put32(rt,mem.read32(addr)); break;
        case 36: put(rt,mem.read8(addr)); break;
        case 37: put(rt,mem.read16(addr)); break;
        case 39: put(rt,mem.read32(addr)); break;
        case 40: mem.write8(addr,uint8_t(b)); break;
        case 41: mem.write16(addr,uint16_t(b)); break;
        case 43: mem.write32(addr,y); break;
        case 49: { uint32_t v=mem.read32(addr); std::memcpy(&ctx->f[rt],&v,4); break; }
        case 51: break; // PREF is a non-binding cache hint.
        case 55: put(rt,mem.read64(addr)); break;
        case 57: { uint32_t v; std::memcpy(&v,&ctx->f[rt],4); mem.write32(addr,v); break; }
        case 63: mem.write64(addr,b); break;
        default: unsupported(pc,word);
        }
        ctx->pc=next;
        ctx->in_delay_slot=false;
        delay=branch;
    }
}

static void run(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime) {
    slice(rdram,ctx,runtime,/*SLICE*/32);
}

// Static code may contain a trap where a non-branch instruction was not
// translated. Execute exactly that word and resume the compiled function.
bool repair(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime, uint32_t pc, uint32_t word) {
    if(!eligible(pc) || ctx->in_delay_slot || runtime->memory().read32(pc)!=word) return false;
    const unsigned op=word>>26, fn=word&63;
    if((op>=1 && op<=7) || (op>=20 && op<=23) ||
       (!op && (fn==8 || fn==9 || fn==12)) || (op==17 && ((word>>21)&31)==8)) return false;
    ctx->pc=pc;
    slice(rdram,ctx,runtime,1);
    return ctx->pc==pc+4;
}
}
'''
