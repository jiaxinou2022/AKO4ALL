# 同步
检查 ame.acquire 的所有权位，成功后清 amestatus，运算结束读取状态并 ame.release，传播错误码。不能在 kernel 内读写计时器。driver 在每个入口两侧用 fence rw,rw 与有序原子操作排空访存，再读周期和指令数。SF 的两段测量分别计数后相加。
