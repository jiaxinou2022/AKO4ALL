"""Build reviewed entity summaries from normalized BDLv1-mini sections.

Each extraction rule names its evidence pages and required anchors. Unknown
revisions fail closed instead of assigning old semantic labels to new text.
Complete source blocks, including tables and code, stay in the local cache.
"""

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core.knowledge.schema import Card, count_tokens
from core.target_loader import ROOT
from tools.doc_pipeline.dispatch import dispatch

DOC = "new/BDLv1-mini-硬件与编程手册.pdf"
ARCHIVE = "unimplemented_archive"
OUTPUTS = {
    "common": "common/cards_generated/bdl.jsonl",
    "cmodel": "cmodel/cards_generated/bdl.jsonl",
    ARCHIVE: "archive_unimplemented/bdl.jsonl",
}


def norm(text):
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[\s|\x60*_]", "", text)


@dataclass(frozen=True)
class Entity:
    key: str
    pages: str
    title: str
    anchors: str
    aliases: str
    summary: str
    scope: str
    # Each instruction family uses a single binding and shape contract.
    names: str = ""
    binding: str = ""
    read_only: str = ""
    shape: str = ""
    state: str = ""
    parent: str = ""

    @property
    def page_numbers(self):
        for span in self.pages.split(","):
            ends = list(map(int, span.split("-")))
            yield from range(ends[0], ends[-1] + 1)


MEM = "memory_hierarchy"
SYNC = "sync_and_state"
HW = "hw_microarch"
ISA = "isa_semantics"

# Unnumbered mechanisms in chapter 3. Match entity names and physical
# constraints together so an isolated occurrence in the index cannot qualify.
MECHANISMS = (
    Entity(
        "spm_epoch",
        "79-80",
        "SPM 范围计数清零边界",
        "Bank conflict MRFD complete overflow 流水事件 清除",
        "SPM profiler epoch overflow 计数器 清零 溢出 完成数",
        "片上暂存区按范围统计请求、完成和冲突事件。清除范围计数会连同相应溢出标记一起清掉，但已经采样且尚未成熟的流水事件仍可能在后续周期到达。"
        "因此在新统计区间刚开始时，完成数可以高于发出数。比较两个区间前要先核对采样边界及在途请求，避免把跨边界完成误判为重复响应。",
        HW,
        parent="spm_banks",
    ),
    Entity(
        "spm_route",
        "78-80",
        "SPM 区域冻结与向量未命中转发",
        "Local MRFD 配置冻结 quiesce recovery NoC",
        "MRFD region freeze forwarding NoC 转发 未命中 冻结",
        "向量入口先区分已启用的本地区域及矩阵数据区域。两者都未命中时，向量请求通过片上网络主口转发，目标是否合法由系统总线进一步判断。这项规则仅适用于向量入口。"
        "首请求后若地址配置已冻结，重新设置区域前需先停止接收、排空并恢复。不能把兼容保留字段作为全局转发开关。",
        MEM,
        parent="spm_banks",
    ),
    Entity(
        "matrix_tlb",
        "80,86",
        "RVMMem 地址翻译维护与排空",
        "RVMMem flush.done PSLVERR 宏指令 排空",
        "RVMMem TLB flush cancel 排空 地址翻译 维护",
        "矩阵访存模块在刷新或取消地址翻译状态前，需要先排空所有尚未退休的访存宏指令，维护期间停止接收新的宏指令。收到刷新确认只表明请求被确认，软件还需独立核对流水线是否排空。"
        "调试配置写入与外部刷新在指定访问阶段重叠时，写入会报错且不提交，应将这种错误同地址范围检查分开。",
        SYNC,
    ),
    Entity(
        "event_debug",
        "80,100,151",
        "Event 调试窗口与双相位计数",
        "EVENT_CTRL0 consumerMask phaseValid p0ArriveCnt p1ArriveCnt Query",
        "EVENT_CTRL0 phase wait debug 消费者掩码 相位 调试窗口",
        "普通事件窗口同一槽位读时执行查询，写时报告到达。读取返回查询结果，要观察完整控制字段需使用只读调试窗口。"
        "先检查事件是否已创建以及消费者许可掩码，再确认等待项是否已绑定对应编号。两个相位分别累计到达次数，期望计数已配置且至少有一相可继续接收时，相位有效位才成立。",
        SYNC,
        parent="event",
    ),
    Entity(
        "cache",
        "11-12,122",
        "E6 缓存主口与非缓存通路",
        "Uncache master2 master3 master4 master5 I-Cache D-Cache",
        "cache bypass 缓存 旁路 标量主口 Host Dev AXI4",
        "在板级 E6 架构中，主机通过 SoC AXI 访问外存与设备公开窗口。设备端的指令缓存和数据缓存共享缓存主口，非缓存请求则从独立主口发出，绕过一级缓存。"
        "诊断访存路径时先区分发起端，再看访问属性。主机和设备各自的缓存主口分别是 master2、master3，非缓存主口分别是 master4、master5。"
        "该表说明连线，未提供可直接代入算子计时的命中率或替换开销。",
        MEM,
    ),
    Entity(
        "tcm",
        "12,14,165",
        "紧耦合存储的物理容量与映射窗口",
        "紧耦合存储 ITCM DTCM 有效容量 地址窗口",
        "TCM ITCM DTCM 容量 窗口 地址空间 instruction data",
        "手册把指令紧耦合存储与数据紧耦合存储分开，前者存放指令，后者承载数据。两者各有独立地址段，并共用总线窗口。"
        "规划代码和栈的位置时要分别核对物理有效容量、段边界和映射窗口。落在解码范围内不能证明该段具有同等大小的可用空间。"
        "本机模型与板级手册的容量口径有差异，使用时以当前目标配置和链接布局为准。",
        MEM,
    ),
    Entity(
        "spm_banks",
        "14-15,124",
        "SPM 单端口分区与读写冲突",
        "单端口 SRAM Bank 读写互斥 连续分布 32B",
        "SPM scratchpad bank 片上缓存 片上存储 读写互斥 冲突 并发",
        "手册中的片上暂存区由多个连续编址的单端口存储体组成。一个 Bank 内的读和写互斥，不能把该端口的读写能力简单相加得到并行吞吐。"
        "估计分片是否相互干扰时，要分别计算输入、输出和搬运请求落入的物理区间，再根据映射查验是否命中同一存储体。"
        "当前 CModel 可用窗口与板级默认值不同，实际地址和容量取本地配置，冲突代价需要实测。",
        MEM,
    ),
    Entity(
        "ddr",
        "3,16",
        "DDR 有效带宽与跨时钟桥折损",
        "DDR4-1600 CDC 50% 80% 12.8GB/s 5.12GB/s",
        "DDR CDC 带宽 利用率 折损 effective bandwidth 外存 片外内存",
        "手册的 DDR4-1600 估算分两步。先从理论带宽中扣除经过跨时钟桥的折损，再乘总线利用率。示例从 12.8 GB/s 出发，扣除 50% 的桥接损耗后按 80% 利用率折算，得到 5.12 GB/s。"
        "外存控制器地址窗口、CPU 可访问范围和实际安装容量分别描述不同属性。该示例只用于解释板级估算方法，不能推定当前模拟器的有效传输率。",
        MEM,
    ),
    Entity(
        "dma",
        "15-16,89",
        "DMA 异步完成与任务状态",
        "DMA Img2col FENCE 独立执行 Event 描述符 组完成位图 组错误位图",
        "DMA async 异步 搬运 完成 等待 描述符 数据就绪 fence",
        "DMA 可执行多维数据搬运及 Img2col。提交任务后它独立推进，标量执行到同步点时，搬运未必完成。消费目标缓冲前要查询搬运完成状态或等待对应事件。"
        "调试时区分描述符存储、组完成位图与组错误位图，不能用描述符已写入推断数据有效。任务完成与错误状态需按相同的硬件线程及组号解释。"
        "该机制用于理解设备行为，当前候选内核不能自行发射搬运命令。",
        SYNC,
    ),
    Entity(
        "event",
        "15-16,80",
        "Event 生产者到达与消费者等待",
        "64个ID 多个生产者 多个消费者 Arrive Event",
        "Event Arrive producer consumer 事件 到达计数 等待 依赖 同步",
        "一个事件编号可以关联多个生产者和消费者。手册给出 64 个编号，范围为 0 至 63。生产者完成关联工作后报告到达，消费者等待该事件满足预设条件，然后继续后续操作。"
        "例如一个输入来自搬运引擎，另一个输入由向量单元准备。只有两边都就绪后才能使用需要这两个输入的矩阵操作。"
        "推理同步条件时要先明确谁报告到达，谁等待，以及预期到达数。",
        SYNC,
    ),
    Entity(
        "mix",
        "13-14,16,120",
        "标量、向量和矩阵混用的数据依赖",
        "RVV RVM FENCE vRF 交换 一致性",
        "跨单元 混用 代价 标量交换 矩阵向量 栅栏 依赖 同步 mixed pipeline",
        "矩阵结果可通过单向路径送入向量寄存器文件。标量处理器要消费后端写出的结果时，须保证前序向量和矩阵工作已经完成。"
        "手册建议让中间值尽量停留在当前计算单元可访问的位置，减少处理器与向量单元之间的标量交换，同时优先从片上暂存区供数。"
        "这些建议涉及数据一致性和依赖次序。手册在这些页面没有给出固定切换延迟，优化前后应测量整段执行时间。",
        SYNC,
    ),
    Entity(
        "ppmu",
        "73,89,117-118,151",
        "PPMU 工作计数、快照与采样缓冲",
        "PPMU PAGE_SELECT WORK_COUNTER SNAPSHOT_COUNTER Ping Pong",
        "PPMU profiler ping pong counter snapshot 性能计数器 采样 快照 计数槽",
        "性能监视单元把调试控制和性能采样划分到不同接口。读数前先确认计数页和槽位使能，再区分当前工作计数与快照计数。"
        "手册中两组计数槽均以 8 字节递增，槽的低 32 位给出对应读数。采样状态还记录写入的 Bank、双缓冲区是否已满及有效行数。"
        "板级资料有不同基址口径，不能用控制页推算采样地址。使用本机运行器提供的计数结果，未接通的事件保留未知。",
        HW,
    ),
    Entity(
        "rvv_width",
        "3,12-13,17,150",
        "向量寄存器宽度与元素范围",
        "VLEN 256bit 32B 64位元素 RVV",
        "RVV VLEN vRF vector e64 寄存器 向量宽度 元素个数 64位",
        "向量寄存器文件包含 32 个寄存器，每个宽 256 位，即 32 字节。一个寄存器在元素宽度为 32 位时容纳 8 个元素，缩小元素宽度时可相应增加元素数量。"
        "手册明确排除涉及 64 位元素的标准向量指令。判断单次操作能否覆盖一整行时，先结合数据元素宽度和实际行长，再核对本地整数向量白名单。"
        "手册列出的浮点能力不构成候选内核的可用指令清单。",
        HW,
    ),
    Entity(
        "ztt_regs",
        "41-42,44,150",
        "Ztt 矩阵输入与累加寄存器编址",
        "M_COUNT ACC_COUNT M_ROW_BYTES ACC_ROW_BYTES ACC_BASE mr5",
        "Ztt Acc0 MRF Acc 寄存器容量 累加器 编址 矩阵寄存器 register",
        "Ztt 手册默认布局有 8 个输入矩阵寄存器与 8 个累加寄存器。输入寄存器保存 A 或 B，累加寄存器保存 C。各有 16 行，每行分别为 32 和 64 字节。"
        "累加寄存器从编号 8 起，Acc0 对应 8。类型描述符与相应寄存器共用编号。矩阵访存时还要区分角色位和低四位编号。"
        "这里描述规范默认参数，实际模型的分块上限和行距以受信接口为准，不能通过编号推导内存基址。",
        HW,
    ),
    Entity(
        "un",
        "46,69,72",
        "amestatus.UN 黏性标志的检查顺序",
        "amestatus 0x800 黏性 纯读取 UN 非法指令",
        "amestatus UN sticky W0C 状态位 清除 非法指令 类型组合 操作失败",
        "矩阵状态寄存器的最低位记录不支持的类型或操作组合。一旦置位，即使后续执行了受支持的操作也会保留。只读访问不清除此位，有写入意图时将对应位写零才清除。"
        "判定某一次操作是否受支持，需先清除遗留状态，再观察该操作正常完成后的标志。固定字段、寄存器编号或访存角色非法则属于异常路径，不能仅根据该位判断。"
        "这是对状态机的解释，不授权候选直接读写控制寄存器。",
        SYNC,
    ),
)


# Chapter 4 contains 53 delimited assembly signatures. Bind closely related
# variants together, preserving differences in destination/modifier semantics.
INSTRUCTIONS = (
    Entity(
        "scalar",
        "11,17",
        "标量整数读写的数据方向",
        "RV64 整数加载 存储",
        "scalar load store 标量 整数加载 内存写回",
        "标量处理器通过整数加载取得内存操作数，经过运算后再经整数存储写回。算子中的指针偏移要与实际访问单元相符，行距、元素个数和字节偏移分别核对。"
        "验证尾行时同时检查首个有效地址和最后一次访存所覆盖的范围。具体操作必须通过各自目标的编译与反汇编审核。",
        ISA,
        "lb lh lw ld lbu lhu lwu sb sh sw sd",
        "加载写整数目的，存储写内存",
        "基址与存储源",
        "RV64 标量整数",
        "手册仅列举数据通路，未在此处定义异常细节",
    ),
    Entity(
        "rvv_io",
        "11-12,17",
        "RVV 连续向量装载与写回",
        "连续 跨步 索引访存 vRF",
        "vector load store 访存 连续 向量读写",
        "手册用向量寄存器文件到存储系统的数据通路区分连续、跨步和索引访问。对连续的 32 位元素行，先确认有效元素数量与实际行距，再检查最后一次写入是否落在有效区间。"
        "示意图中其他访存形式需要单独核对白名单，不能随连续向量读写一并启用。",
        ISA,
        "vle32.v vse32.v",
        "加载写向量目的，存储写内存",
        "基址及存储源",
        "32 位元素",
        "本节仅说明访存通路，未定义异常细节",
        "rvv_width",
    ),
    Entity(
        "ztt_tiles",
        "44,49-50",
        "Ztt 有效尺寸与尾块配置",
        "TMMAX TKMAX TNMAX limit 实际生效值",
        "tile mkn 剪裁 尺寸 尾块",
        "三条配置指令分别选择 A 与 C 的行数、参与点积的长度及 C 的列数。配置值受当前模式限制，非零目的寄存器返回实际值。"
        "分块遍历时用生效值推进并单独处理尾块。尺寸可以暂设为零，相关访存和计算仍要求该维度为正。手册尺寸编码与本机叶函数有差异，调用时遵循受信接口。",
        ISA,
        "msettilem msettilek msettilen",
        "更新选定尺寸，rd 可接收返回值",
        "取执行前 rs1",
        "无符号 XLEN 请求，受尺寸和每行容量限制",
        "非法编码触发异常，配置和 UN 保持",
        "ztt_regs",
    ),
    Entity(
        "ztt_types",
        "45,51-52",
        "输入和累加类型描述符的符号与饱和",
        "Sign SAT MBA Size 低32位",
        "signed SAT Sign MBA descriptor 有符号 饱和 块外",
        "类型写入保留原有寄存器数据，不能代替装载或初始化。标准整数描述符以位 30 表示有符号属性，置一时有符号。位 29 控制回绕或饱和，不能给不支持饱和的输入格式强行置位。"
        "位 19 的 MBA 管理有效块之外的写入策略，低八位给出载荷位宽。",
        ISA,
        "msettyp asettyp",
        "只修改指定 Md 或 Ad",
        "rs1 低 32 位",
        "M 与 Acc 使用各自描述符",
        "无效描述符可置 UN，原数据及原描述符保持",
        "ztt_regs",
    ),
    Entity(
        "ztt_load",
        "53",
        "矩阵块加载的行步长、对齐与尾拍",
        "stride XLEN 32B MBA 角色",
        "stride alignment load 行距 步长 对齐 尾拍 片上缓存",
        "基址与无符号行步长以字节为单位，步长至少覆盖每行有效字节。基址按元素传输宽度向上取整到字节对齐，偶数核还要求原始命令基址按 32 字节对齐。"
        "翻译前检查同页范围时要覆盖最后一个完整传输拍，翻译后的实际范围须位于 SPM 窗口内。",
        ISA,
        "mls.st",
        "写 M 或 Acc，块外位受 MBA 控制",
        "基址、步长与内存数据",
        "A 为 m×k，B 为 n×k，C 为 m×n，C 单元 32 位",
        "类型不支持可置 UN，访问检查失败报告 Load 异常",
        "ztt_regs",
    ),
    Entity(
        "ztt_store",
        "53-54",
        "有效矩阵块逐行存储",
        "有效元素 行序 Store 32位",
        "store writeback 行步长 有效区 写回",
        "按 A、B 或 C 角色选择寄存器及逻辑形状，按行号和行内偏移递增写出有效元素。输出步长取实际字节间距，不能将每行元素数直接当成地址增量。"
        "C 即使使用较窄的数值类型也按 32 位存储单元传输。还要检查最后一拍覆盖的完整物理范围。",
        ISA,
        "mss.st",
        "目的为内存，寄存器作源",
        "mr、基址和步长",
        "A 为 m×k，B 为 n×k，C 为 m×n",
        "运行时 Store 错误可保留早先成功写入的数据",
        "ztt_regs",
    ),
    Entity(
        "ztt_mma",
        "46,55-56",
        "矩阵乘累加与 K 维分块",
        "点积 旧C 零初值 类型组合",
        "MMA GEMM matmul K分块 乘累加 B转置 权重布局",
        "左输入按 m 行 k 列组织，右输入按 n 行 k 列组织，每一行保存逻辑右矩阵的一列。沿 K 维分段时先装入一次 C 的初值，各段继续累加到同一目的寄存器，全部完成后再存储有效区。"
        "每段按当前有效长度更新 k，定位子块时保留原始行步长。",
        ISA,
        "mmulacc.2d",
        "Acc 既是旧 C 又是新 C，必须预先初始化",
        "ms1 和 ms2",
        "A 与 B 同类型，C 有效形状 m×n",
        "组合不支持时检查 UN，尺寸或容量非法触发异常",
        "ztt_regs",
    ),
    Entity(
        "gettyp",
        "51-52",
        "读取类型描述符",
        "零扩展 初始状态 MBA",
        "type query 读取 类型查询",
        "两条指令分别取得输入矩阵与累加寄存器关联的完整类型信息。返回值包含有效块之外的写入策略，读取描述符不会重新解释寄存器数据。初始状态读回为零，不能据此推断已经配置了可计算类型。",
        ISA,
        "mgettyp agettyp",
        "目的为整数 rd",
        "Md 或 Ad",
        "32 位描述符零扩展至 XLEN",
        "寄存器类别或编号非法触发异常，UN 保持",
    ),
    Entity(
        "transpose",
        "53-55",
        "有效 C 块转置写回",
        "转置 源形状 Store",
        "transpose 转置 写回",
        "按源累加块检查容量，然后把源块的每一列依次写成一个输出行。源 m 行 n 列在目标内存中变成 n 行 m 列。计算最低行步长时应使用转置后的行长度，并为最后一次传输保留足够空间。",
        ISA,
        "mss.tst",
        "写转置后内存",
        "Acc、基址和步长",
        "仅角色 C，每行 m 个 32 位单元",
        "角色非法触发异常，写错误走 Store 路径",
    ),
    Entity(
        "mul",
        "56-57",
        "以零初值执行矩阵乘法",
        "零值 乘加 参考模型",
        "GEMM 矩阵乘法 零初值",
        "输入矩阵的每一对行构成一个点积，结果写到输出有效区。运算从目的类型的零值开始，整数采用零，浮点采用正零。沿收缩维度继续累积其他子块时要保留已有部分和，避免再次从零开始。",
        ISA,
        "mmul.2d",
        "Acc 仅作目的，无旧 C 输入",
        "ms1 和 ms2",
        "A 为 m×k，B 为 n×k",
        "类型或属性组合不支持时检查 UN",
    ),
    Entity(
        "sparse_mma",
        "48-49,58-59",
        "稀疏矩阵乘法与后续累加",
        "MXFP4 4:8 逻辑K",
        "sparse 稀疏 乘累加",
        "右矩阵的载荷采用压缩格式，每组逻辑位置由元数据指定有效元素。使用相同的逻辑 K 定位两侧数据，不能把压缩列数当作完整点积长度。首块以零为初值，后续块可在原有结果上继续累加。",
        ISA,
        "mmulsp.2d mmulspacc.2d",
        "累加形式读写同一 Acc，普通形式只写结果",
        "ms1、ms2 与位置数据",
        "MXFP4 输入，B 为 4:8 稀疏格式",
        "编号或容量非法触发异常，UN 保持",
    ),
    Entity(
        "groupmode",
        "46,59-60",
        "矩阵多核模式切换",
        "四核协同 立即数 前序",
        "group mode 四核 协作",
        "矩阵单核模式与四核协作使用不同的尺寸分配规则。切换前先等待前序工作完成，已经发出的操作沿用旧配置。退出协作模式还要确保所有参与核的前序协作任务完成，之后再更新模式。",
        ISA,
        "msetgroupmode msetgroupmodei",
        "写模式，rd 可接收新值",
        "rs1 低两位或立即数",
        "合法值为 0 或 2，立即数高三位为零",
        "保留模式触发非法指令异常",
    ),
    Entity(
        "widen",
        "60-61",
        "完整输入寄存器扩宽",
        "扩宽 重叠 目的组",
        "widen 原地转换 类型",
        "转换读取整个源寄存器，范围不随有效块尺寸缩小。预先完整初始化源数据并设置目的描述符，按物理行和行内低位到高位读取。执行整数扩宽时需要保持符号属性一致，再按有符号或无符号选择扩展规则。",
        ISA,
        "mconv.ew",
        "源与目的允许重叠，更新目的组类型",
        "执行前 ms1 及目的描述符",
        "连续 2 或 4 个 M",
        "目的组未对齐或越界触发非法指令异常",
    ),
    Entity(
        "factor",
        "62-63",
        "块缩放系数加载",
        "Factor 除以32 除以16",
        "factor scaling 缩放因子",
        "按行从内存读取缩放系数字节。MX 依据本核的 K 长度除以 32 向上取整，NV 依据 K 长度除以 16 向上取整。地址寄存器给出基址与字节行距，分块计算时要核对当前行和对应的分组位置。",
        ISA,
        "mlfactor.mx mlfactor.nv",
        "写关联 Factor 槽，保留原矩阵载荷",
        "基址、步长与内存系数",
        "A 或 B 对应的 M",
        "响应出错时不写对应拍，先前成功写入可保留",
    ),
    Entity(
        "sparse_meta",
        "48,64",
        "稀疏位置元数据加载",
        "Sparse 逻辑K 8的倍数",
        "metadata 稀疏 位置编码",
        "为右矩阵单独加载稀疏位置数据。压缩载荷与位置编码对应同一逻辑 K，单独准备位置缓冲并确保末次读取也能覆盖完整访问拍。多核协作还需核对各核切分后的逻辑长度，避免整体合法而局部不满足分组条件。",
        ISA,
        "mlsparse",
        "更新关联 Sparse 状态",
        "基址、步长与位置数据",
        "B 角色，整体及本核逻辑 K 为非零的 8 的倍数",
        "角色或容量非法触发异常",
    ),
    Entity(
        "matrix_event",
        "64-66",
        "矩阵事件到达、等待、清除和查询",
        "meventphase Sync eventTrigger",
        "event wait 事件同步 相位",
        "到达需等待相关前序矩阵任务完成，等待操作收到触发后才解除后序阻塞。清除释放目标集合，查询则在响应握手后保存相位。处理器收到的指令回执不保证同步请求已对外完成，读取相位前需考虑查询顺序。",
        ISA,
        "m.arrive.eventid m.wfe.eventid m.clear.eventid m.inquire.eventid",
        "按操作更新事件或查询相位",
        "整数 rs1",
        "事件号 0 至 63，等待计数取低 16 位",
        "保留字段非法触发异常",
    ),
    Entity(
        "fence",
        "66-67",
        "标量内存顺序与矩阵同步",
        "pred succ 访问集合",
        "fence barrier 栅栏",
        "前后访问集合选择设备输入、设备输出、主存读和主存写。两个集合均非空时，需要结合发出栅栏时的协作模式等待此前矩阵操作。若即将退出协作模式，应先完成原模式的同步，再恢复普通模式。",
        ISA,
        "fence",
        "没有数据目的寄存器",
        "前后访问集合",
        "各 4 位，无操作数形式选择全部",
        "保留事件相位，不能代替事件查询或清除",
    ),
    Entity(
        "csr",
        "67-69",
        "控制状态寄存器原子访问",
        "写入意图 立即数 XLEN",
        "CSR Zicsr 只读 状态",
        "交换、置位和清位三组操作分别具有寄存器和立即数形式。交换操作始终具有写入意图，目的为零寄存器时不读取旧值。置位和清位始终读取旧值，源为零寄存器或立即数为零时可用于纯读取。",
        ISA,
        "csrrw csrrwi csrrs csrrsi csrrc csrrci",
        "按指令修改 CSR，rd 可接收旧值",
        "执行前 rs1 或立即数",
        "XLEN 访问，立即数为 5 位",
        "向只读 CSR 发起写入意图触发异常",
    ),
)


VECTOR_EXTENSIONS = (
    Entity(
        "sfu",
        "19-24",
        "特殊函数的掩码与近似结果",
        "NX vstart LMUL FP32",
        "SFU special 近似值 三角函数 指数",
        "特殊函数逐元素处理参与计算的输入。有效区由起始位置、有效长度和掩码共同限定，未参与的目的元素保留原值。正弦及余弦以输入乘以 π 再除以二作为角度，不能直接传入弧度值。各函数的特殊值与异常条件要逐项核对。",
        ISA,
        "vsfu.exp2.v vsfu.log2.v vsfu.rcp.v vsfu.sigmoid.v vsfu.rsqrt.v vsfu.sin.v vsfu.cos.v vsfu.tanh.v",
        "写 vd 有效区，保留其他位置",
        "vs2 与可选掩码",
        "SEW 为 32，寄存器组按 LMUL 对齐",
        "普通估算新增 NX，未参与元素不引入异常",
    ),
    Entity(
        "fp8",
        "25-27",
        "直接转换为低精度浮点",
        "FP16 BF16 E4M3 E5M2",
        "FP8 quantize 低精度 量化",
        "转换前核对源格式及目的精度。两种变体在目标指数和尾数的位宽分配上不同，特殊值和溢出处理需要分别查表。测试时区分正常数、非规格数和超出目标表示范围的值，并检查当前舍入与冲零设置。",
        ISA,
        "vcvt.fp8e4m3 vcvt.fp8e5m2",
        "转换结果写 vd",
        "vs2 与掩码",
        "源为 FP16 或 BF16，目的为 FP8",
        "核对浮点异常标志与冲零条件",
    ),
    Entity(
        "scale",
        "25,27-28",
        "生成分组量化系数",
        "E8M0 mxElemFmt qTypeMax",
        "MX group scale 系数",
        "生成系数时先选择后续量化的目标格式以确定对应最大有限值，得到的缩放系数自身始终采用 E8M0。需要区分缩放系数和最终量化载荷，后者由独立的量化操作产生。分组组织还要与下一步读取系数的顺序一致。",
        ISA,
        "vcvtm.scale",
        "写系数目的 vd",
        "vs2 与掩码",
        "FP16 或 BF16 输入，分组输出 E8M0",
        "保留格式选择值造成非法编码",
    ),
    Entity(
        "quant",
        "25,28-32",
        "利用已有系数执行分组量化",
        "E8M0 E4M3 vs1 FP16",
        "MXFP4 NVFP4 quantization 分组量化",
        "不同目标格式对应不同的系数类型与分组长度。MX 从系数寄存器的最低字节起按顺序读取 E8M0，NV 使用 E4M3。即使主数据占用多个寄存器，系数也取自同一来源。注意主数据和系数下标的推进速率不同。",
        ISA,
        "vcvtm.fp4 vcvtm.fp8e4m3 vcvtm.fp8e5m2 vcvtn.fp4",
        "目的 vd 接收量化结果",
        "vs2、vs1 与掩码",
        "MX 每 32 个元素一组，NV 每 16 个一组",
        "按对应格式检查溢出与异常标志",
    ),
    Entity(
        "broadcast",
        "32-33",
        "按首元素位模式广播",
        "LMUL vstart 重叠",
        "broadcast 广播 位模式",
        "跨多个目的寄存器时仍按同一个源寄存器的首元素广播。起始位置和有效长度针对整个目的组编号，越过单个寄存器边界不会重新计数。未参与位置保持原值，广播本身不执行舍入或格式转换。",
        ISA,
        "vtredmv",
        "目的组不能与源重叠",
        "vs2 的第一个元素",
        "LMUL 取 1、2、4、8，掩码位固定为一",
        "正常完成清零 vstart，不新增浮点异常",
    ),
    Entity(
        "fp_cfg",
        "33-35",
        "浮点控制状态更新",
        "vfpcfg fpRelu sew16FpFmt fpFlush fpsat",
        "floating config 冲零 配置",
        "更新浮点配置后，按顺序接纳的新操作使用新配置。已经接纳的操作继续沿用其原来的状态。选择半精度格式不会改变整数元素宽度，负数置零也仅对支持该行为的计算路径生效。",
        ISA,
        "vsetfpcfg",
        "更新本核 vfpcfg 低四位",
        "立即数 uimm4",
        "四位立即数全部组合有效",
        "保持 vl、vtype、vstart 及已有异常标志",
    ),
    Entity(
        "broadcast_cfg",
        "35-37",
        "向量跨核广播配置",
        "sourceId executeMask strideW",
        "source mask 源核 掩码 广播",
        "配置选择唯一源核及参与执行的核，允许写入新的无符号字节步长或沿用源核旧值。配置完成通知表明相关核接纳了配置，不能据此认定此前的计算和访存均已结束。配置更新后还需核对实际执行集合。",
        ISA,
        "vbcfg",
        "写广播状态，无普通整数结果",
        "rs1 与配置字段",
        "源核编号 0 至 3，执行掩码四位",
        "非广播时掩码必须为零",
    ),
    Entity(
        "vector_event",
        "37-40",
        "向量事件请求的实际完成条件",
        "eventId masterId expectCnt",
        "vector event 向量事件 触发",
        "向量任务的接收回执与外部到达握手分开。报告到达前应完成相关前序工作。等待操作收到匹配触发后才能放行后续向量指令。查询还会保存后续到达所需的管理编号，清除请求的具体效果由外部事件模块决定。",
        ISA,
        "v.arrive.eventid v.wfe.eventid v.clear.eventid v.inquire.eventid",
        "查询可写 rd 并保存管理编号",
        "等待取 rs1 的期望计数",
        "事件号六位，计数十六位",
        "等待和清除的保留位非法会触发异常",
    ),
)


def signatures(blocks):
    """Only parse explicit instruction signatures, never a partial code sample."""
    result = {}
    for label, source in zip(blocks, blocks[1:]):
        if label["text"] not in ("汇编助记符：", "指令写法"):
            continue
        text = source["text"].strip(chr(96) + "\n ")
        name, operands = re.split("[（；]", text, maxsplit=1)[0].split(" ", 1)
        if name in result:
            raise ValueError(f"duplicate signature {name}")
        result[name] = (operands.strip(), source["page"])
    return result


def allow(manifest, mnemonic):
    def matches(key):
        return any(re.fullmatch(pattern, mnemonic) for pattern in manifest[key])

    return matches("allow") and not matches("deny")


# The RA native path is separately attested, never a candidate ASM whitelist.
LEAF = {
    "msettilem": 0x53,
    "msettilek": 0x53,
    "msettilen": 0x53,
    "msettyp": 0x51,
    "asettyp": 0x51,
    "mls.st": 0x54,
    "mss.st": 0x56,
    "mmulacc.2d": 0x4A,
}


def route(entity, manifests, leaf_opcodes):
    names = entity.names.split()
    if not names:
        return "cmodel", "Physical design reference only, no candidate ISA permission"
    if entity.key == "scalar" and all(
        allow(manifests[t], n) for t in ("ra_cmodel", "ame_current") for n in names
    ):
        return "common", "Pure scalar operations in both baseline manifests"
    if all(allow(manifests["ra_cmodel"], n) for n in names):
        return "cmodel", "RA candidate allowlist"
    if all(n in LEAF and LEAF[n] in leaf_opcodes for n in names):
        return "cmodel", "Trusted SoC leaf only, candidate uses func.call"
    return (
        ARCHIVE,
        "No approved path in these kernel profiles for the documented variant",
    )


def extract(entity, blocks, sigs, manifests, leaf_opcodes):
    pages = set(entity.page_numbers)
    evidence = [
        b
        for b in blocks
        if b["page"] <= max(pages)
        and any(b["page"] <= i <= b["end_page"] for i in pages)
    ]
    text = norm("\n".join(b["text"] for b in evidence))
    names = entity.names.split()
    missing = [
        token for token in entity.anchors.split() + names if norm(token) not in text
    ]
    if missing:
        raise ValueError(f"{entity.key} no longer matches the source: {missing}")
    target, reason = route(entity, manifests, leaf_opcodes)
    body = entity.summary
    details = {}
    ops = []
    extensions = []
    if names:
        if entity.key in ("scalar", "rvv_io"):
            operands = "寄存器与地址"
            ops = ["llvm.load", "llvm.store"]
            extensions = ["RV64IM" if entity.key == "scalar" else "RVV-integer-subset"]
        else:
            operands = " / ".join(dict.fromkeys(sigs[n][0] for n in names))
            if any(sigs[n][1] not in pages for n in names):
                raise ValueError(f"misplaced signature in {entity.key}")
            if target == "cmodel":
                ops = ["func.call"]
                extensions = ["Ztt-v0.7-signed-i8"]
            else:
                ext = {"csr": "Zicsr", "fence": "RV64I"}.get(
                    entity.key, "RVV-custom" if names[0].startswith("v") else "Ztt-v0.7"
                )
                extensions = [ext]
        details = dict(
            mnemonics=entity.names,
            operands=operands,
            binding=entity.binding,
            read_only=entity.read_only,
            shape=entity.shape,
            state=entity.state,
        )
        body += f"{entity.binding}。{entity.shape}。{entity.state}。"
        if names[0] in LEAF and target == "cmodel":
            body += "仅通过受信叶函数 ako_ztt 使用，候选中不写汇编。"
    elif entity.key == "rvv_width":
        extensions = ["RVV-integer-subset"]
    aliases = list(dict.fromkeys(names + entity.aliases.split()))

    card = Card(
        id="bdl_" + entity.key,
        kind="hardware",
        target=target,
        scope=entity.scope,
        dialects=sorted({op.split(".")[0] for op in ops}),
        isa_exts=extensions,
        ops=ops,
        aliases=aliases,
        title=entity.title,
        body=body,
        source_ref=f"{DOC}#p{entity.pages}",
        wrong_right_snippet="",
        verified_by="doc_unverified",
        parent_id=(
            "bdl_" + entity.parent if entity.parent and target == "cmodel" else None
        ),
        details=details,
        **(dispatch(entity.key) if target != ARCHIVE else {}),
    )
    return card, dict(
        id=card.id,
        target=target,
        reason=reason,
        source_ref=card.source_ref,
        tokens=count_tokens(body),
        evidence_anchors=entity.anchors.split(),
    )


def write_cards(targets, cards):
    for target, part in OUTPUTS.items():
        out = targets / part
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            "".join(
                json.dumps(c.to_dict(), ensure_ascii=False) + "\n"
                for c in cards
                if c.target == target
            ),
            encoding="utf-8",
        )


def build(
    block_path,
    targets,
    inventory_path=ROOT
    / "evaluation/reports/knowledge/export_knowledge_inventory.json",
):
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    reviewed = {
        r["path"]: r["sha256"]
        for r in inventory["files"]
        if r["status"] == "normalized"
    }
    # Page references and prose summaries were reviewed for this revision.
    # Do not silently apply them to a newly exported manual or an extra PDF.
    if reviewed != {
        DOC: "387cbbc7b8d8aa45f27fd9f9e2e65b07c49ce3103ebc82bc0381da8c62ea1661"
    }:
        raise ValueError("Review new normalized inputs and refresh extraction rules")
    blocks = list(map(json.loads, block_path.read_text(encoding="utf-8").splitlines()))
    if not blocks or any(b["source_file"] != DOC for b in blocks):
        raise ValueError("Unexpected source in normalized stream")
    sigs = signatures(blocks)
    entities = MECHANISMS + INSTRUCTIONS + VECTOR_EXTENSIONS
    assigned = [
        n
        for ent in entities
        if ent.key not in ("scalar", "rvv_io")
        for n in ent.names.split()
    ]
    if sorted(assigned) != sorted(sigs):
        raise ValueError(f"Review instruction families: {set(assigned) ^ set(sigs)}")
    manifests = {
        target: yaml.safe_load((targets / target / "isa_manifest.yaml").read_text())
        for target in ("ame_current", "ra_cmodel")
    }
    hardware = {
        target: yaml.safe_load((targets / target / "hardware_spec.yaml").read_text())
        for target in manifests
    }
    leaf_path = "backends/cmodel/soc/ztt.S"
    trusted = json.loads((targets / "ra_cmodel/soc/trusted.json").read_text())
    leaf = (ROOT / leaf_path).read_text()
    if hashlib.sha256(leaf.encode()).hexdigest() != trusted[leaf_path]:
        raise ValueError("Unreviewed Ztt leaf")
    opcodes = {int(x, 16) for x in re.findall(r"^\s*ztt (0x[0-9a-f]+),", leaf, re.M)}
    cards, rows = zip(*(extract(e, blocks, sigs, manifests, opcodes) for e in entities))
    report = dict(
        source_file=DOC,
        source_sha256=reviewed[DOC],
        leaf_sha256=trusted[leaf_path],
        coverage=chapter_coverage(entities),
        normalized_sha256=hashlib.sha256(block_path.read_bytes()).hexdigest(),
        signature_count=len(sigs),
        counts={k: sum(c.target == k for c in cards) for k in OUTPUTS},
        conflicts=conflicts(blocks, hardware, opcodes),
        entities=list(rows),
    )
    return cards, report


# A section without a safe kernel interpretation remains available in the
# local normalized manual. No unreviewed prose is indexed by default.
CHAPTERS = (
    (1, 2, "Front matter and table of contents. No searchable facts."),
    (3, 4, "Board overview. Keep vector width and DDR assumptions only."),
    (
        5,
        10,
        "Board integration, boot, clocks, reset and interrupts. Not the runner ABI.",
    ),
    (11, 16, "Compute, memory and synchronization. Quarantine board addresses."),
    (17, 40, "Vector scope and custom extension signatures. Archive unapproved forms."),
    (41, 70, "Ztt instruction families. Only the attested leaf is usable here."),
    (71, 72, "CSR reference. Explain unsupported-state behavior, no CSR permission."),
    (73, 74, "Address map used for conflict checks. Never copy into a kernel."),
    (75, 80, "SPM lifecycle, routing and counter epochs. Omit register programming."),
    (81, 88, "Retain matrix translation ordering. Omit debug register dumps."),
    (89, 91, "Keep DMA completion and PPMU interfaces. Exclude reset controls."),
    (92, 100, "Event phases and binding. Repeated channel slots remain offline."),
    (101, 109, "Board peripherals, clock and storage controllers outside kernel ABI."),
    (110, 116, "Debug access and interrupt routing outside kernel ABI."),
    (
        117,
        119,
        "Profiler slot semantics. Exclude board IRQ and external device controls.",
    ),
    (120, 120, "Developer notes on data movement between compute units."),
    (121, 121, "Physical floor plan, no execution contract."),
    (
        122,
        126,
        "Appendix component overview corroborates memory and cache organization.",
    ),
    (127, 149, "Port wiring and board peripherals, not candidate operations."),
    (150, 151, "Verify register geometry, event debug and profiler interfaces."),
    (152, 157, "Board clock and reset sequencing, not candidate operations."),
    (
        158,
        164,
        "Address duplicates and board peripherals. Do not reuse board addresses.",
    ),
    (165, 167, "Verify TCM mapping versus capacity. Exclude interrupt apertures."),
)


def chapter_coverage(entities):
    result = []
    for first, last, reason in CHAPTERS:
        ids = [
            "bdl_" + e.key
            for e in entities
            if any(first <= p <= last for p in e.page_numbers)
        ]
        result.append(
            dict(
                pages=[first, last],
                disposition="selected" if ids else "offline_only",
                entities=ids,
                rationale=reason,
            )
        )
    return result


def conflicts(blocks, hardware, opcodes):
    raw = "\n".join(b["text"] for b in blocks if b["page"] == 14)
    sizes = {
        name.strip(): int(size) * 1024
        for name, size in re.findall(
            r"\|\s*((?:ITCM |DTCM )?容量)\s*\|\s*(\d+) KiB\s*\|", raw
        )
    }
    active = hardware["ra_cmodel"]["memory_hierarchy"]
    result = []
    for unit, manual in (
        ("SPM", sizes["容量"]),
        ("TCM", sizes["ITCM 容量"] + sizes["DTCM 容量"]),
    ):
        model = active[unit]["capacity_bytes"]
        if manual != model:
            result.append(
                dict(
                    field=unit + ".capacity_bytes",
                    source_ref=DOC + "#p14",
                    manual=manual,
                    model=model,
                    action="Do not adopt board capacity or addresses. Keep ra_cmodel/hardware_spec.yaml.",
                )
            )
    words = {}
    for b in blocks:
        if b["kind"] != "table" or not b["text"].startswith("| 31:25 |"):
            continue
        op = b["heading"].split()[-1]
        if op in LEAF:
            field = b["text"].splitlines()[2].split("|")[1].strip()
            words[op] = int(field, 2)
    if set(words) != set(LEAF):
        raise ValueError("Review Ztt funct7 table extraction")
    for op, manual in words.items():
        model = LEAF[op]
        if model in opcodes and manual != model:
            result.append(
                dict(
                    field=op + ".funct7[31:25]",
                    source_ref=DOC + "#p49-50",
                    manual=hex(manual),
                    model=hex(model),
                    action="Keep backends/cmodel/soc/ztt.S. Never substitute the PDF encoding.",
                )
            )
    runner = (ROOT / "backends/cmodel/soc/runner.cpp").read_text()
    for label, pattern in (
        ("SPM Data", r"cfg.spm_base==(0x[0-9a-f]+)"),
        ("PPMU Profiler", r"constexpr unsigned base=(0x[0-9a-f]+)"),
    ):
        local = re.search(pattern, runner).group(1)
        address_map = "\n".join(b["text"] for b in blocks if b["page"] == 73)
        addr = re.search(r"\| " + label + r" [^|]+\| (0x[0-9A-F]+)", address_map).group(
            1
        )
        if int(addr, 16) != int(local, 16):
            result.append(
                dict(
                    field=label + ".base",
                    source_ref=DOC + "#p73",
                    manual=addr,
                    model=local,
                    action="Keep backends/cmodel/soc/runner.cpp. Ignore board addresses.",
                )
            )
    gem = hardware["ame_current"]["memory_hierarchy"]
    for name in ("L1", "L2"):
        if not gem[name]["capacity_bytes"]:
            result.append(
                dict(
                    field=f"gem5_minor.{name}",
                    source_ref=DOC + "#p12",
                    model=0,
                    action="Exclude board cache information from gem5_minor and common.",
                )
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--blocks", type=Path, default=ROOT / "build/knowledge_norm/blocks.jsonl"
    )
    parser.add_argument("--targets", type=Path, default=ROOT / "targets")
    parser.add_argument(
        "--audit",
        type=Path,
        default=ROOT / "evaluation/reports/knowledge/routing_audit.json",
    )
    parser.add_argument(
        "--inventory",
        type=Path,
        default=ROOT / "evaluation/reports/knowledge/export_knowledge_inventory.json",
    )
    args = parser.parse_args()
    cards, report = build(args.blocks, args.targets, args.inventory)
    write_cards(args.targets, cards)
    args.audit.parent.mkdir(exist_ok=True, parents=True)
    args.audit.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(report["counts"])


if __name__ == "__main__":
    main()
