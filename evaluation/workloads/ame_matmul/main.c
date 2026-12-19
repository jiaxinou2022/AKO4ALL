extern int ame_matmul(const int *, const int *, int *, uint64_t);

int main(int argc, char **argv) {
  if (argc != 3) return 10;
  long input = open_file(argv[1], 1);
  uint64_t tiles;
  if (input < 0 || transfer(6, input, &tiles, 8) || !tiles || tiles > 256) return 11;
  int *a = read_buffer(input, tiles * 64);
  int *b = read_buffer(input, 64);
  int *out = output_buffer(tiles * 64);
  if (!a || !b || !out) return 12;
  struct measurement begin = begin_measurement();
  int status = ame_matmul(a, b, out, tiles);
  struct measurement m = end_measurement(begin);
  if (status) return status;
  close_file(input);
  long output = open_file(argv[2], 5);
  if (output < 0 || transfer(5, output, out, tiles * 64)) return 13;
  close_file(output);
  fprintf(stderr, "AME_ROI name=matmul cycles=%llu instructions=%llu\n",
          (unsigned long long)m.cycles, (unsigned long long)m.instructions);
  return 0;
}
