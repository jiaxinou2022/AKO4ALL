extern void ame_rmsnorm(const float *, const float *, float *, uint64_t);

int main(int argc, char **argv) {
  if (argc != 3) return 10;
  long input = open_file(argv[1], 1);
  uint64_t n;
  if (input < 0 || transfer(6, input, &n, 8) || !n || n > 4096) return 11;
  float *x = read_buffer(input, n * 4);
  float *weight = read_buffer(input, n * 4);
  float *out = output_buffer(n * 4);
  if (!x || !weight || !out) return 12;
  struct measurement begin = begin_measurement();
  ame_rmsnorm(x, weight, out, n);
  struct measurement m = end_measurement(begin);
  close_file(input);
  long output = open_file(argv[2], 5);
  if (output < 0 || transfer(5, output, out, n * 4)) return 13;
  close_file(output);
  fprintf(stderr, "AME_ROI name=rmsnorm cycles=%llu instructions=%llu\n",
          (unsigned long long)m.cycles, (unsigned long long)m.instructions);
  return 0;
}
