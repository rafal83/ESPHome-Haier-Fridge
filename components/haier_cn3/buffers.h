#pragma once
#include <cstddef>

namespace haier_cn3_protocol {
struct BufferSizes {
  size_t edges, frames, raw, history, boot_per_channel, raw_history;
};
constexpr BufferSizes buffer_sizes(bool compact) {
  return compact ? BufferSizes{256, 16, 8, 64, 8, 32}
                 : BufferSizes{1024, 64, 32, 512, 32, 128};
}
}  // namespace haier_cn3_protocol
