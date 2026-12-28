// StandardV1: SYSCTRL boots independent harts sharing one SPM and clock.
// Only host transport and observations belong here. All math is guest code.
#include "single_core/kmh_soc.hpp"
#include "vector_cmodel/elf_image.hpp"
#include <algorithm>
#include <array>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
#include <vector>

using u64 = std::uint64_t;
using namespace single_core;
static void check(bool ok, const std::string& why) {
    if (!ok) throw std::runtime_error(why);
}

int main(int argc, char** argv) try {
    check(argc == 4, "usage: ako-soc-runner ELF request.bin output.bin");
    const auto image = runner::ElfImage::load_file(argv[1]);
    const auto req = image.find_symbol("ako_request");
    check(req && req->size == 256, "missing request ABI");
    KmhSoc soc;
    auto& core = soc.runtime().core();
    const auto mem = core.memory(), spm = core.spm();
    const auto& cfg = core.config();
    for (const auto& seg : image.segments()) {
        const auto addr = seg.virtual_address;
        check(addr >= cfg.tcm_base && addr < cfg.tcm_base+0xc0000 &&
              seg.memory_size <= cfg.tcm_base+0xc0000-addr, "ELF overlaps stack");
        for (u64 i=0; i<seg.memory_size; ++i)
            mem->store_u8(addr+i,image.memory()->load_u8(addr+i));
    }
    std::ifstream input(argv[2], std::ios::binary);
    // Window metadata, then one seven-argument request per active hart.
    std::array<u64,4> header{};
    input.read(reinterpret_cast<char*>(header.data()),sizeof(header));
    const auto [harts,size,start,length] = header;
    check(input && harts && harts<=soc.active_harts() && cfg.spm_base==0x10000000 &&
          size<=0x1fe000 && start<=size && length<=size-start, "invalid SPM window");
    auto sys = [&](unsigned off, unsigned value){
        check(soc.access(0x08000000+off,4,true,value,15).response==SocResponse::Okay,"SYSCTRL");
    };
    for (unsigned h=0; h<harts; ++h) {
        std::array<u64,7> args{};
        input.read(reinterpret_cast<char*>(args.data()),sizeof(args));
        for (unsigned i=0; i<7; ++i) mem->store_u64(req->value+h*64+i*8,args[i]);
        mem->store_u64(req->value+h*64+56,UINT64_MAX);
        const auto entry=image.find_symbol(h ? "ako_entry_"+std::to_string(h) : "_start");
        check(bool(entry),"missing hart entry");
        sys(4096*h+16,entry->value);
    }
    std::vector<unsigned char> data(size);
    input.read(reinterpret_cast<char*>(data.data()),size);
    check(input.good(),"short packet");
    for (u64 i=0;i<size;++i) spm->store_u8(cfg.spm_base+i,data[i]);
    // A separate read-only C=0 block for the signed matrix multiply.
    for (unsigned i=0;i<4096;++i) spm->store_u8(0x101fe000+i,0);
    sys(12,0);
    for (unsigned h=0;h<harts;++h) sys(h*4096,0);

    constexpr unsigned base=0x08020000;
    auto enable = [&](unsigned off,u64 value) {
        check(soc.access(base+off,8,true,value,255).response==SocResponse::Okay,"PPMU enable");
    };
    // Page 0 slots 190..193 are CPU0..3 !sleep. RVM and SPM may be unwired.
    enable(0x288,1); // slot 64
    enable(0x290,(u64{1}<<44)|(u64{3}<<62)); // 172, 190..191
    enable(0x298,3); // 192..193
    enable(0,1);
    std::array<u64,4> loads{},mmas{},stores{},vectors{},last{};
    std::map<u64,u64> samples;
    u64 steps=0,total=0;
    auto& control=core.control();
    do {
        const auto pending=control.outputs().offload_requests;
        for(unsigned h=0;h<harts;++h)
            if(!control.outputs().cpus[h].halted) ++samples[control.outputs().cpus[h].pc];
        auto status=soc.step();
        ++steps;
        check(status.ok(),status.detail);
        for (unsigned h=0;h<harts;++h) {
            const auto& cpu=control.outputs().cpus[h];
            check(!cpu.trapped,"trap hart "+std::to_string(h)+" pc "+std::to_string(cpu.pc)+" "+cpu.diagnostic);
            if(!last[h] && cpu.halted && cpu.retired) last[h]=steps;
            const auto& after=control.outputs().offload_requests[h];
            for(const auto& p:pending[h]) {
                if(!p || std::any_of(after.begin(),after.end(),[&](const auto& q){
                    return q && q->seq_id==p->seq_id;
                })) continue;
                const auto raw=p->raw_instruction;
                if(p->kind==runner::OffloadKind::Rvv) ++vectors[h];
                if((raw&127)==0x2b) {
                    if((raw>>25)==0x54) ++loads[h];
                    if((raw>>25)==0x4a) ++mmas[h];
                    if((raw>>25)==0x56) ++stores[h];
                }
            }
        }
    } while((!core.idle() || !soc.runtime().aii().idle()) && steps<10000000);
    check(steps<10000000,"model step limit");
    enable(0,0);
    auto counter=[&](unsigned slot) {
        auto v=soc.access(base+0x1000+8*slot,8,false);
        if(v.response==SocResponse::SlvErr) return std::string("null");
        check(v.response==SocResponse::Okay,"PPMU read");
        return std::to_string(v.data);
    };
    std::cout<<"{\"harts\":[";
    for(unsigned h=0;h<harts;++h) {
        check(mem->load_u64(req->value+64*h+56)==0,"missing kernel success on hart "+std::to_string(h));
        check(!core.ztt_config(h).state().unsupported,"unsupported Ztt state");
        const auto retired=control.outputs().cpus[h].retired;
        total+=retired;
        std::cout<<(h?",":"")<<"{\"hart\":"<<h<<",\"retired\":"<<retired
                 <<",\"halt_step\":"<<last[h]<<",\"ppmu_awake\":"<<counter(190+h)
                 <<",\"rvv\":"<<vectors[h]<<",\"ztt_load\":"<<loads[h]
                 <<",\"ztt_mma\":"<<mmas[h]<<",\"ztt_store\":"<<stores[h]<<"}";
    }
    for(u64 i=0;i<size;++i) {
        auto v=spm->load_u8(cfg.spm_base+i);
        if(i>=start && i<start+length) data[i]=v;
        else check(data[i]==v,"input or guard changed at "+std::to_string(i));
    }
    for(unsigned i=0;i<4096;++i) check(spm->load_u8(0x101fe000+i)==0,"C=0 changed");
    std::ofstream out(argv[3],std::ios::binary);
    out.write(reinterpret_cast<char*>(data.data()+start),length);
    check(out.good(),"output write failed");
    const auto& bank=core.shared_spm_bank().counters();
    std::cout<<"],\"spm_transport\":{\"requests\":"<<bank.requests
             <<",\"physical_reads\":"<<bank.physical_reads
             <<",\"physical_writes\":"<<bank.physical_writes<<"}";
    std::cout<<",\"ppmu_spm_slot172\":"<<counter(172)<<",\"ppmu_rvm_slot64\":"<<counter(64)
             <<",\"model_steps\":"<<steps<<",\"guest_retired\":"<<total<<",\"pc_step_samples\":{";
    bool first=true;
    for(auto [pc,n]:samples) {
        std::cout<<(first?"":",")<<"\""<<std::hex<<pc<<std::dec<<"\":"<<n;
        first=false;
    }
    std::cout<<"}}\n";
    return 0;
} catch(const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
