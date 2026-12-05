#pragma once
#include <array>
#include <cstdint>

namespace haier_cn3_protocol {
struct Frame {
  uint64_t start_us{}, end_us{};
  std::array<uint8_t, 20> data{};
  bool structure_ok{}, checksum_ok{}, corrected{};
};

// No ESP dependency: the exact embedded parser can also replay Logic edges on PC.
class Decoder {
 public:
  uint32_t fragments{}, glitches{};
  void reset() {
    have_edge_ = false; run_count_ = 0; active_ = false; have_low_ = false;
  }
  // Offline only: consume completed runs at EOF, without inventing a final
  // edge or closing an incomplete frame. Matches the finite Logic CSV decoder.
  template<class Emit> void end_capture(Emit emit) {
    for (unsigned i = 0; i < run_count_; ++i) symbol(runs_[i], emit);
    run_count_ = 0;
  }
  template<class Emit> void edge(uint64_t us, bool level, Emit emit) {
    if (have_edge_ && us > edge_us_ && level != level_) {
      run({edge_us_, us, level_}, emit);
      edge_us_ = us; level_ = level;
    } else if (!have_edge_) {
      have_edge_ = true; edge_us_ = us; level_ = level;
    } else if (us <= edge_us_) {
      reset(); have_edge_ = true; edge_us_ = us; level_ = level;
    }
  }
 private:
  struct Run { uint64_t a, b; bool high; };
  std::array<Run, 3> runs_{};
  unsigned run_count_{};
  bool have_edge_{}, level_{}, have_low_{}, low_ok_{}, active_{}, bad_{}, corrected_{};
  uint64_t edge_us_{}, start_{};
  unsigned bits_{};
  bool trailing_{};
  std::array<uint8_t, 20> data_{};
  static bool near(uint64_t width, unsigned target) {
    return width >= target - 350 && width <= target + 350;
  }
  template<class Emit> void run(Run r, Emit emit) {
    runs_[run_count_++] = r;
    // Keep two runs pending so a <=5 us interior glitch can be merged.
    if (run_count_ < 3) return;
    if (runs_[0].high == runs_[2].high && runs_[0].high != runs_[1].high &&
        runs_[1].b - runs_[1].a <= 5) {
      runs_[0].b = runs_[2].b; run_count_ = 1; ++glitches;
      if (active_) corrected_ = true;
      return;
    }
    symbol(runs_[0], emit);
    runs_[0] = runs_[1]; runs_[1] = runs_[2]; run_count_ = 2;
  }
  template<class Emit> void symbol(Run r, Emit emit) {
    const uint64_t width = r.b - r.a;
    if (!r.high) { have_low_ = true; low_ok_ = near(width, 1000); return; }
    if (near(width, 5000)) {
      if (active_) {
        if (bits_ == 161) {
          uint8_t sum = 0;
          for (unsigned i = 0; i < 19; ++i) sum = uint8_t(sum + data_[i]);
          emit(Frame{start_, r.a, data_, !bad_ && !trailing_, sum == data_[19], corrected_});
        } else ++fragments;
      }
      active_ = true; start_ = r.a; bits_ = 0; data_.fill(0);
      bad_ = !have_low_ || !low_ok_; corrected_ = false; trailing_ = false;
    } else if (active_) {
      bool one = near(width, 3000);
      if ((!one && !near(width, 1000)) || !have_low_ || !low_ok_) bad_ = true;
      if (bits_ < 160) data_[bits_ / 8] |= uint8_t(one << (7 - bits_ % 8));
      else if (bits_ == 160) trailing_ = one;
      if (++bits_ > 176) { active_ = false; ++fragments; }
    }
    have_low_ = false;
  }
};

inline bool fridge_code(uint8_t raw) { return raw >= 2 && raw <= 10 && raw % 2 == 0; }
inline bool freezer_code(uint8_t raw) { return raw >= 8 && raw <= 16 && raw % 2 == 0; }
inline bool mapped(const Frame &f) { return f.structure_ok && f.checksum_ok && f.data[0] == 0xAA; }
}  // namespace haier_cn3_protocol
