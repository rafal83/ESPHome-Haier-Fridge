#pragma once
#include <array>
#include <cstdint>
#include <limits>

namespace haier_cn3_protocol {
struct EdgeBlock {
  static constexpr unsigned CAPACITY = 32;
  uint64_t start_us{}, end_us{};
  uint32_t first_index{}, capture_dropped{}, generation{}, levels{};
  uint8_t count{};
  std::array<uint32_t, CAPACITY> offsets{};
};

// Store the original sampled levels, including glitches and repeated levels.
// Blocks never bridge a known loss, a capture pause or a timestamp wrap.
class EdgeBatcher {
 public:
  void start() { block_.count = 0; ++generation_; }
  template<class Emit> void flush(Emit emit) {
    if (block_.count) emit(block_);
    block_.count = 0;
  }
  uint64_t last_us() const { return block_.end_us; }
  template<class Emit> void edge(uint64_t us, uint32_t index, uint32_t lost, bool level, Emit emit) {
    if (block_.count && (block_.capture_dropped != lost ||
        index != block_.first_index + block_.count || us < block_.end_us ||
        us - block_.start_us > std::numeric_limits<uint32_t>::max())) flush(emit);
    if (!block_.count) {
      block_.start_us = us; block_.first_index = index; block_.capture_dropped = lost;
      block_.generation = generation_; block_.levels = 0;
    }
    block_.offsets[block_.count] = uint32_t(us - block_.start_us);
    if (level) block_.levels |= uint32_t(1) << block_.count;
    ++block_.count; block_.end_us = us;
    if (block_.count == EdgeBlock::CAPACITY) flush(emit);
  }
 private:
  EdgeBlock block_{};
  uint32_t generation_{};
};
}  // namespace haier_cn3_protocol
