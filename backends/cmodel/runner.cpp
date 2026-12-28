// Host transport only. The guest computes every byte of the answer.
#include "single_core/kmh_soc.hpp"
#include "single_core/runtime_elf.hpp"
#include <array>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
#include <vector>

using u64 = std::uint64_t;
static void check(bool ok, const std::string& why) {
    if (!ok) throw std::runtime_error(why);
}

int main(int argc, char** argv) try {
    check(argc == 4, "usage: ako-ra-runner ELF request.bin output.bin");
    const auto image = single_core::runner::ElfImage::load_file(argv[1]);
    const auto req = image.find_symbol("ako_request");
    check(req && req->size == 64, "missing request ABI");
    single_core::KmhSoc soc;
    auto& runtime = soc.runtime();
    auto& core = runtime.core();
    single_core::boot_tcm_elf(runtime, image);
    core.control().request_halt(0, false);
    const auto mem = core.memory(), spm = core.spm();
    const auto& cfg = core.config();
    std::ifstream input(argv[2], std::ios::binary);
    // Little-endian host. Seven arguments, used SPM bytes, output offset and length.
    std::array<u64, 10> header{};
    input.read(reinterpret_cast<char*>(header.data()), sizeof(header));
    const auto size = header[7], start = header[8], length = header[9];
    check(input && cfg.spm_base == 0x10000000 && size <= cfg.spm_bytes &&
          start <= size && length <= size - start, "invalid SPM window");
    std::vector<unsigned char> data(size);
    input.read(reinterpret_cast<char*>(data.data()), size);
    check(input.good(), "short input");
    for (u64 i = 0; i < size; ++i) spm->store_u8(cfg.spm_base+i, data[i]);
    for (unsigned i = 0; i < 7; ++i) mem->store_u64(req->value+8*i, header[i]);
    mem->store_u64(req->value+56, UINT64_MAX);

    u64 steps = 0;
    std::map<u64,u64> samples;
    while (!core.idle() && steps < 10000000) {
        ++samples[core.control().outputs().cpus[0].pc];
        auto result = runtime.step();
        ++steps;
        check(result.status.ok(), "runtime: " + result.status.detail);
        const auto& cpu = core.control().outputs().cpus[0];
        check(!cpu.trapped, "trap: " + cpu.diagnostic);
    }
    check(core.idle() && runtime.aii().idle(), "model step limit or pending offload");
    check(mem->load_u64(req->value+56) == 0, "kernel did not return success");
    for (u64 i = 0; i < size; ++i) {
        const auto value = spm->load_u8(cfg.spm_base+i);
        if (i >= start && i < start+length) data[i] = value;
        else check(data[i] == value, "input or guard changed at offset " + std::to_string(i));
    }
    std::ofstream out(argv[3], std::ios::binary);
    out.write(reinterpret_cast<char*>(data.data()+start), length);
    check(out.good(), "output write failed");
    std::cout << "{\"model_steps\":" << steps << ",\"guest_retired\":"
              << core.control().outputs().cpus[0].retired << ",\"pc_step_samples\":{";
    bool first = true;
    for (auto [pc, count] : samples) {
        std::cout << (first ? "" : ",") << "\"" << std::hex << pc << std::dec
                  << "\":" << count;
        first = false;
    }
    std::cout << "}}\n";
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
