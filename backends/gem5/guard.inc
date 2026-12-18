// Separate diagnostic ELF. Save exact input bytes before invoking the kernel.
static unsigned char copy[1 << 20] __attribute__((section(".noinit")));
static struct { unsigned char *data; size_t size; int input; } ranges[12];
static unsigned total;
static volatile uint64_t stamp __attribute__((section(".noinit")));
static void *allocate(size_t size) {
  used = ((used + 63u) & ~(size_t)63u) + 64;
  if (total >= 12 || used + 64 > sizeof(copy) || size > sizeof(copy)-used-64)
    return NULL;
  unsigned char *p = arena + used;
  ranges[total].data = p;
  ranges[total++].size = size;
  memset(p-64, 0x39, 64);
  memset(p+size, 0x93, 64);
  used += size + 64;
  return p;
}
static void snapshot_input(unsigned char *p, size_t size) {
  ranges[total-1].input = 1;
  for (size_t i=0;i<size;i++) copy[p-arena+i]=p[i];
}
static int guards_ok(void) {
  extern unsigned char __stack_bottom[], __stack_top[];
  fprintf(stderr, "STACK %llu %llu\n", (unsigned long long)(uintptr_t)__stack_bottom, (unsigned long long)(uintptr_t)__stack_top);
  fprintf(stderr, "STAMP %llu\n", (unsigned long long)(uintptr_t)&stamp);
  for (unsigned j=0;j<total;j++) {
    unsigned char *p=ranges[j].data;
    long size=ranges[j].size;
    fprintf(stderr, "BUFFER %llu %llu %d\n", (unsigned long long)(uintptr_t)p, (unsigned long long)size, ranges[j].input);
    for (long i=-64;i<size+64;i++) {
      if (i>=0 && i<size && !ranges[j].input) continue;
      unsigned char expected=i<0 ? 0x39 : i>=size ? 0x93 : copy[p-arena+i];
      if (p[i]!=expected) {
        fprintf(stderr,"error: protected buffer %u address=%llu\n",j,
                (unsigned long long)(uintptr_t)(p+i));
        return 0;
      }
    }
  }
  return 1;
}
