#pragma once
#include <algorithm>
#include <cstdint>
#include <vector>

namespace haier {
struct EmulationStep {
  std::vector<uint8_t> trigger, tx;
  uint32_t delay_ms{100};
};
// Exact-match, one-shot sequence, no retries, wildcard, frame builder or polling.
// The YAML validator supplies only documented/validated steps. Empty by default.
class EmulationSequence {
 public:
  std::vector<EmulationStep> steps;
  bool arm(uint64_t now,uint32_t lifetime_ms) {
    disarm();
    if(steps.empty() || steps.size()>8 || lifetime_ms>30000 || lifetime_ms<100) return false;
    for(size_t i=0;i<steps.size();i++)
      if(steps[i].tx.empty() || steps[i].tx.size()>96 || steps[i].trigger.size()>96 ||
         (i>0 && steps[i].trigger.empty()) || steps[i].delay_ms<20) return false;
    active_=true; index_=0; deadline_=now+uint64_t(lifetime_ms)*1000;
    matched_=steps[0].trigger.empty(); due_=now+uint64_t(steps[0].delay_ms)*1000;
    return true;
  }
  void disarm() { active_=false; matched_=false; buffer_.clear(); overflow_=false; }
  bool active(uint64_t now) { if(active_ && now>=deadline_) disarm(); return active_; }
  void receive(const uint8_t *p,size_t n,bool boundary,uint64_t now) {
    if(!active(now)) return;
    if(buffer_.size()+n>96) overflow_=true;
    if(!overflow_) buffer_.insert(buffer_.end(),p,p+n);
    if(boundary) finish_rx(now);
  }
  void finish_rx(uint64_t now) {
    if(!active(now)) return;
    if(!matched_ && !overflow_ && buffer_==steps[index_].trigger && !buffer_.empty()) {
      matched_=true; due_=now+uint64_t(steps[index_].delay_ms)*1000;
    }
    buffer_.clear(); overflow_=false;
  }
  const std::vector<uint8_t>* pending(uint64_t now) {
    return active(now) && matched_ && now>=due_?&steps[index_].tx:nullptr;
  }
  void sent(uint64_t now) {
    if(!active(now) || !matched_) return;
    index_++; buffer_.clear(); matched_=false; overflow_=false;
    if(index_>=steps.size()) disarm();
  }
 private:
  bool active_{false}, matched_{false}, overflow_{false};
  size_t index_{0};
  uint64_t due_{0}, deadline_{0};
  std::vector<uint8_t> buffer_;
};
}
