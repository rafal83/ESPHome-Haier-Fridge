#pragma once
#include "components/haier_cn3/pulse_decoder.h"
#include "components/haier_cn3/edge_capture.h"
#include "components/haier_cn3/buffers.h"
#include <cassert>
#include <vector>

inline void test_cn3() {
  using namespace haier_cn3_protocol;
  constexpr auto compact = buffer_sizes(true), standard = buffer_sizes(false);
  static_assert(compact.history > 0 && compact.raw_history > 0 && compact.edges > 0);
  static_assert(compact.edges < standard.edges && compact.frames < standard.frames);
  static_assert(standard.history == 512 && standard.boot_per_channel == 32 && standard.raw_history == 128);
  EdgeBatcher batcher;
  std::vector<EdgeBlock> blocks;
  auto save_block = [&](const EdgeBlock &b) { blocks.push_back(b); };
  batcher.start();
  for (uint32_t i = 0; i < 35; ++i) batcher.edge(1000 + i * 2, i, 0, i % 2, save_block);
  assert(blocks.size() == 1 && blocks[0].count == 32);
  assert(blocks[0].levels == 0xAAAAAAAA && blocks[0].offsets[31] == 62);
  batcher.edge(1100, 40, 1, true, save_block);  // Explicit loss closes preceding partial block.
  assert(blocks.size() == 2 && blocks[1].count == 3 && blocks[1].first_index == 32);
  batcher.flush(save_block);
  assert(blocks.size() == 3 && blocks[2].capture_dropped == 1 && blocks[2].first_index == 40);
  batcher.start(); batcher.edge(1200, 41, 1, false, save_block); batcher.flush(save_block);
  assert(blocks[3].generation != blocks[2].generation);
  assert(blocks[0].offsets[1] == 2);  // Raw glitches are retained, unlike the decoder filter.
  Decoder decoder;
  std::vector<Frame> frames;
  auto emit = [&](const Frame &f) { frames.push_back(f); };
  uint64_t t = 0;
  decoder.edge(t, false, emit);
  auto run = [&](bool high, unsigned width) {
    decoder.edge(t, high, emit); t += width;
  };
  std::array<uint8_t, 20> data{};
  data[0] = 0xAA; data[3] = 6; data[4] = 12; data[8] = 2; data[10] = 1;
  for (int i = 0; i < 19; ++i) data[19] = uint8_t(data[19] + data[i]);
  auto message = [&](bool bad_timing = false, bool glitch = false) {
    run(false, 1000); run(true, 5000);
    for (unsigned bit = 0; bit < 160; ++bit) {
      run(false, 1000);
      const unsigned width = (data[bit / 8] >> (7 - bit % 8)) & 1 ? 3000 : 1000;
      if (glitch && bit == 40) { run(true, 500); run(false, 2); run(true, width - 502); }
      else run(true, bad_timing && bit == 40 ? 2000 : width);
    }
    run(false, 1000); run(true, 1000);  // trailing zero
  };
  message(); message(false, true); message(true);
  data[19] ^= 1; message();
  // Next sync closes the fourth message; two following runs release lookahead.
  run(false, 1000); run(true, 5000); run(false, 1000); run(true, 1000); run(false, 1000);
  decoder.edge(t, true, emit);
  assert(frames.size() == 4);
  assert(mapped(frames[0]) && frames[0].data[3] == 6);
  assert(mapped(frames[1]) && frames[1].corrected && decoder.glitches == 1);
  assert(!frames[2].structure_ok);
  assert(frames[3].structure_ok && !frames[3].checksum_ok && !mapped(frames[3]));
  assert(fridge_code(2) && fridge_code(10) && !fridge_code(3) && !fridge_code(12));
  assert(freezer_code(8) && freezer_code(16) && !freezer_code(7) && !freezer_code(18));
  decoder.reset();
  const auto count = frames.size();
  // Reset at an arbitrary point must never bridge pre-loss and post-loss bits.
  data[19] ^= 1; message();
  decoder.reset();
  run(false, 1000); run(true, 5000); run(false, 1000); run(true, 1000); run(false, 1000);
  decoder.edge(t, true, emit);
  assert(frames.size() == count);
}
