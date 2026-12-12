"""Runtime telemetry for the PS2 guest interpreter. No model or keys in the APK."""

HELPERS = r'''
static thread_local unsigned batch=32;
static thread_local uint64_t instructions=0;

static unsigned liveSlice(uint32_t pc, PS2Runtime *runtime) {
    using Clock=std::chrono::steady_clock;
    static thread_local unsigned polls=0;
    if((polls++ & 255u)!=0) return batch;
    static thread_local auto last=Clock::now();
    const auto now=Clock::now();
    const auto ms=std::chrono::duration_cast<std::chrono::milliseconds>(now-last).count();
    if(ms<1000) return batch;
    last=now;
    const char *dir=std::getenv("RECOMP_LIVE_DIR");
    if(!dir) return 32;
    static thread_local const auto session=static_cast<unsigned long long>(now.time_since_epoch().count());
    static thread_local unsigned seq=0;
    static thread_local auto tick=runtime->eeScheduler().currentVSyncTick();
    const auto current=runtime->eeScheduler().currentVSyncTick();
    const auto prefix=std::string(dir)+"/.rm-";
    ++seq;
    if(auto *file=std::fopen((prefix+"sample").c_str(),"w")) {
        std::fprintf(file,"%llu %u %u %u %llu %llu %llu\n",session,seq,batch,pc,
            static_cast<unsigned long long>(instructions),static_cast<unsigned long long>(current-tick),
            static_cast<unsigned long long>(ms));
        std::fclose(file);
    }
    tick=current;
    instructions=0;
    unsigned selected=32;
    if(auto *file=std::fopen((prefix+"control").c_str(),"r")) {
        unsigned long long sid=0;
        unsigned ack=0, proposed=0;
        if(std::fscanf(file,"%llu %u %u",&sid,&ack,&proposed)==3 &&
            sid==session && ack<=seq && seq-ack<=6 &&
            (proposed==8 || proposed==16 || proposed==32 || proposed==64))
            selected=proposed;
        std::fclose(file);
    }
    if(batch!=selected) std::fprintf(stderr,"[PS2 live] slice %u -> %u\n",batch,selected);
    batch=selected;
    return batch;
}
'''
